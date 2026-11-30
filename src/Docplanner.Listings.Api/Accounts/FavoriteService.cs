using Dapper;
using Docplanner.Listings.Api.Listings;
using MySqlConnector;

namespace Docplanner.Listings.Api.Accounts;

/// <summary>Favorites of one user and the recommendations built from them.</summary>
public sealed class FavoriteService(MySqlDataSource dataSource, IListingService listings)
{
    private const int MaxFavorites = 500;
    private const int RecommendationCount = 8;

    /// <summary>The favorited offers, most recently added first.</summary>
    public async Task<IReadOnlyList<ListingSummary>> ListAsync(long userId, CancellationToken cancellationToken) =>
        await listings.GetSummariesAsync(await IdsAsync(userId, cancellationToken), cancellationToken);

    /// <summary>Adds an offer. Returns false when there is no such offer or the limit is reached; adding it twice is harmless.</summary>
    public async Task<bool> AddAsync(long userId, long listingId, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var exists = await connection.ExecuteScalarAsync<bool>(
            new CommandDefinition("SELECT EXISTS(SELECT 1 FROM listings WHERE id = @listingId)", new { listingId }, cancellationToken: cancellationToken));
        if (!exists)
        {
            return false;
        }

        await connection.ExecuteAsync(
            new CommandDefinition(
                """
                INSERT IGNORE INTO favorites (user_id, listing_id)
                SELECT @userId, @listingId FROM DUAL WHERE (SELECT COUNT(*) FROM favorites WHERE user_id = @userId) < @max
                """,
                new { userId, listingId, max = MaxFavorites },
                cancellationToken: cancellationToken));
        return true;
    }

    /// <summary>Removes an offer; removing one that is not a favorite is harmless.</summary>
    public async Task RemoveAsync(long userId, long listingId, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        await connection.ExecuteAsync(
            new CommandDefinition("DELETE FROM favorites WHERE user_id = @userId AND listing_id = @listingId", new { userId, listingId }, cancellationToken: cancellationToken));
    }

    /// <summary>Offers that resemble the favorites, best first. Empty when there are no favorites.</summary>
    public async Task<IReadOnlyList<Recommendation>> RecommendAsync(long userId, CancellationToken cancellationToken)
    {
        var favoriteIds = await IdsAsync(userId, cancellationToken);
        if (favoriteIds.Count == 0)
        {
            return [];
        }

        var all = await listings.GetTraitsAsync(cancellationToken);
        var favorites = all.Where(traits => favoriteIds.Contains(traits.Id)).ToList();
        var ranked = Recommender.Rank(favorites, all, RecommendationCount);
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
