using Dapper;
using Docplanner.Listings.Api.Data;
using Docplanner.Listings.Api.Listings;
using Microsoft.Extensions.Caching.Memory;
using MySqlConnector;

namespace Docplanner.Listings.Api.Accounts;

/// <summary>Favorites of one user and the recommendations built from them.</summary>
public sealed class FavoriteService(MySqlDataSource dataSource, IListingService listings, IMemoryCache cache, IConfiguration configuration)
{
    private const int MaxFavorites = 500;
    private const int RecommendationCount = 8;

    // Recommendations compare every offer with every favorite used, so the work grows with both. Only the newest
    // favorites say what the user wants now, and twenty of them bound the cost of one request.
    private const int RankedFavorites = 20;

    private const string TraitsKey = "listing-traits";
    private static readonly SemaphoreSlim TraitsGate = new(1, 1);

    /// <summary>The favorited offers, most recently added first.</summary>
    public async Task<IReadOnlyList<ListingSummary>> ListAsync(long userId, CancellationToken cancellationToken) =>
        await listings.GetSummariesAsync(await IdsAsync(userId, cancellationToken), cancellationToken);

    /// <summary>Adds an offer. Returns false when there is no such offer or the limit is reached; adding it twice is harmless.</summary>
    /// <exception cref="SessionRequiredException">The user no longer exists, for example because a login merged this guest away.</exception>
    public Task<bool> AddAsync(long userId, long listingId, CancellationToken cancellationToken) =>
        DbRetry.RunAsync(() => AddOnceAsync(userId, listingId, cancellationToken), cancellationToken);

    private async Task<bool> AddOnceAsync(long userId, long listingId, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var exists = await connection.ExecuteScalarAsync<bool>(
            new CommandDefinition("SELECT EXISTS(SELECT 1 FROM listings WHERE id = @listingId)", new { listingId }, cancellationToken: cancellationToken));
        if (!exists)
        {
            return false;
        }

        await using var transaction = await connection.BeginTransactionAsync(cancellationToken);
        // One lock per user, taken first: requests of the same user queue here instead of locking ranges of
        // `favorites` in opposite order, which is what made a count-then-insert in one statement deadlock.
        var locked = await connection.ExecuteScalarAsync<long?>(
            new CommandDefinition("SELECT id FROM users WHERE id = @userId FOR UPDATE", new { userId }, transaction, cancellationToken: cancellationToken));
        if (locked is null)
        {
            throw new SessionRequiredException();
        }

        var count = await connection.ExecuteScalarAsync<int>(
            new CommandDefinition("SELECT COUNT(*) FROM favorites WHERE user_id = @userId", new { userId }, transaction, cancellationToken: cancellationToken));
        if (count < MaxFavorites)
        {
            await connection.ExecuteAsync(
                new CommandDefinition(
                    "INSERT IGNORE INTO favorites (user_id, listing_id) VALUES (@userId, @listingId)",
                    new { userId, listingId },
                    transaction,
                    cancellationToken: cancellationToken));
        }

        await transaction.CommitAsync(cancellationToken);
        return true;
    }

    /// <summary>Removes an offer; removing one that is not a favorite is harmless.</summary>
    public Task RemoveAsync(long userId, long listingId, CancellationToken cancellationToken) =>
        DbRetry.RunAsync(async () =>
        {
            await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
            await connection.ExecuteAsync(
                new CommandDefinition("DELETE FROM favorites WHERE user_id = @userId AND listing_id = @listingId", new { userId, listingId }, cancellationToken: cancellationToken));
        }, cancellationToken);

    /// <summary>Offers that resemble the favorites, best first. Empty when there are no favorites.</summary>
    public async Task<IReadOnlyList<Recommendation>> RecommendAsync(long userId, CancellationToken cancellationToken)
    {
        var favoriteIds = await IdsAsync(userId, cancellationToken);
        if (favoriteIds.Count == 0)
        {
            return [];
        }

        var all = await TraitsAsync(cancellationToken);
        var ranking = favoriteIds.Take(RankedFavorites).ToHashSet();
        var saved = favoriteIds.ToHashSet();
        var favorites = all.Where(traits => ranking.Contains(traits.Id)).ToList();
        // Every favorite is left out of the suggestions, also the ones too old to take part in the ranking.
        var ranked = Recommender.Rank(favorites, all.Where(traits => !saved.Contains(traits.Id)), RecommendationCount);
        var summaries = (await listings.GetSummariesAsync(ranked.Select(entry => entry.Offer.Id).ToList(), cancellationToken)).ToDictionary(summary => summary.Id);
        // A user-published offer may be removed between ranking and fetching the summaries.
        var recommendations = new List<Recommendation>(ranked.Count);
        foreach (var entry in ranked)
        {
            if (summaries.TryGetValue(entry.Offer.Id, out var summary))
            {
                recommendations.Add(new Recommendation(summary, entry.Score, entry.SimilarTo, entry.Reasons));
            }
        }

        return recommendations;
    }

    /// <summary>
    /// The facts of every offer, shared by all users for a short time. Without it each request would read the whole
    /// listings table; offers change only when an import runs, so a minute of staleness is harmless.
    /// </summary>
    private async Task<IReadOnlyList<Traits>> TraitsAsync(CancellationToken cancellationToken)
    {
        var seconds = configuration.GetValue("Recommendations:TraitsCacheSeconds", 60);
        if (seconds <= 0)
        {
            return await listings.GetTraitsAsync(cancellationToken);
        }

        if (cache.TryGetValue(TraitsKey, out IReadOnlyList<Traits>? cached) && cached is not null)
        {
            return cached;
        }

        // One request refills the cache; the others wait for it instead of reading the table as well.
        await TraitsGate.WaitAsync(cancellationToken);
        try
        {
            if (cache.TryGetValue(TraitsKey, out cached) && cached is not null)
            {
                return cached;
            }

            var loaded = await listings.GetTraitsAsync(cancellationToken);
            cache.Set(TraitsKey, loaded, TimeSpan.FromSeconds(seconds));
            return loaded;
        }
        finally
        {
            TraitsGate.Release();
        }
    }

    private async Task<List<long>> IdsAsync(long userId, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        return (await connection.QueryAsync<long>(
            new CommandDefinition(
                "SELECT CAST(listing_id AS SIGNED) FROM favorites WHERE user_id = @userId ORDER BY created_at DESC, listing_id DESC",
                new { userId },
                cancellationToken: cancellationToken))).ToList();
    }
}
