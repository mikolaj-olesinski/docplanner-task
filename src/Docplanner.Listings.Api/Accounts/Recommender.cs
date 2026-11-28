namespace Docplanner.Listings.Api.Accounts;

/// <summary>
/// Scores how much an offer resembles one the user favorited. The weights are those of the chat's
/// <c>find_similar</c> tool (chat/tools.py), so both explain "similar" the same way. A missing value scores nothing.
/// </summary>
public static class Recommender
{
    /// <summary>Score from 0 to 10 and the reasons (in Polish) behind it.</summary>
    public static (double Score, List<string> Reasons) Similarity(Traits reference, Traits other)
    {
        var score = 0.0;
        var reasons = new List<string>();

        if (reference.District is not null && reference.District == other.District)
        {
            score += 3;
            reasons.Add($"ta sama dzielnica ({reference.District})");
        }

        var price = Closeness(reference.PricePerM2Pln, other.PricePerM2Pln, 0.3m);
        score += 2 * price;
        if (price > 0.6)
        {
            reasons.Add("podobna cena za m²");
        }

        var area = Closeness(reference.AreaM2, other.AreaM2, 0.4m);
        score += 2 * area;
        if (area > 0.6)
        {
            reasons.Add("podobny metraż");
        }

        if (reference.Rooms is { } a && other.Rooms is { } b)
        {
            var gap = Math.Abs(a - b);
            score += gap switch { 0 => 2, 1 => 1, _ => 0 };
            if (gap == 0)
            {
                reasons.Add($"tyle samo pokoi ({a})");
            }
        }

        var shared = new List<string>();
        if (reference.Balcony == true && other.Balcony == true) shared.Add("balkon");
        if (reference.Parking == true && other.Parking == true) shared.Add("parking");
        if (reference.Elevator == true && other.Elevator == true) shared.Add("winda");
        score += shared.Count;
        if (shared.Count > 0)
        {
            reasons.Add("oba mają: " + string.Join(", ", shared));
        }

        return (Math.Round(score, 1), reasons);
    }

    /// <summary>The best <paramref name="limit"/> offers that are not favorites, each scored against its closest favorite.</summary>
    public static IReadOnlyList<(Traits Offer, double Score, long SimilarTo, List<string> Reasons)> Rank(
        IReadOnlyCollection<Traits> favorites, IEnumerable<Traits> candidates, int limit)
    {
        var favoriteIds = favorites.Select(f => f.Id).ToHashSet();
        return candidates
            .Where(candidate => !favoriteIds.Contains(candidate.Id))
            .Select(candidate =>
            {
                var best = favorites.Select(favorite => (Favorite: favorite, Result: Similarity(favorite, candidate))).MaxBy(pair => pair.Result.Score);
                return (Offer: candidate, best.Result.Score, SimilarTo: best.Favorite.Id, best.Result.Reasons);
            })
            .Where(entry => entry.Score > 0)
            .OrderByDescending(entry => entry.Score)
            .ThenByDescending(entry => entry.Offer.Id)
            .Take(limit)
            .ToList();
    }

    private static double Closeness(decimal? a, decimal? b, decimal tolerance) =>
        a is null || b is null ? 0 : (double)Math.Max(0m, 1 - Math.Abs(a.Value - b.Value) / (tolerance * Math.Max(a.Value, b.Value)));
}
