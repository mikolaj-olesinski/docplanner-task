using System.ComponentModel.DataAnnotations;
using Microsoft.AspNetCore.Mvc;

namespace Docplanner.Listings.Api.Listings;

/// <summary>Search, filter, sort and paging options of <c>GET /api/listings</c>. Every filter is optional.</summary>
/// <param name="Q">Words to find in the title or description. Every word must appear; accents and case are ignored.</param>
/// <param name="City">Only offers in this city. Accents and case are ignored.</param>
/// <param name="District">Only offers in this district. Accents and case are ignored.</param>
/// <param name="MinPrice">Lowest price in PLN.</param>
/// <param name="MaxPrice">Highest price in PLN.</param>
/// <param name="MinArea">Smallest area in square metres.</param>
/// <param name="MaxArea">Largest area in square metres.</param>
/// <param name="MinRooms">Fewest rooms.</param>
/// <param name="MaxRooms">Most rooms.</param>
/// <param name="Market">Only <c>primary</c> or only <c>secondary</c> market offers.</param>
/// <param name="Balcony"><c>true</c> keeps only offers whose description says there is a balcony, loggia or terrace. Unprocessed offers are excluded.</param>
/// <param name="Parking"><c>true</c> keeps only offers with a garage or parking space.</param>
/// <param name="Elevator"><c>true</c> keeps only offers in a building with an elevator.</param>
/// <param name="MaxFee">Highest monthly building fee in PLN. Offers without a stated fee are excluded.</param>
/// <param name="Sort">Sort order: <c>relevance</c>, <c>newest</c>, <c>priceAsc</c>, <c>priceDesc</c>, <c>pricePerM2Asc</c> or <c>areaDesc</c>. Defaults to <c>relevance</c> when <c>q</c> is given, otherwise <c>newest</c>.</param>
/// <param name="Page">Page number, starting at 1.</param>
/// <param name="PageSize">Offers per page, 1 to 100.</param>
public sealed record ListingQuery(
    [FromQuery(Name = "q")][property: MaxLength(200)] string? Q = null,
    [FromQuery(Name = "city")][property: MaxLength(100)] string? City = null,
    [FromQuery(Name = "district")][property: MaxLength(100)] string? District = null,
    [FromQuery(Name = "minPrice")][property: Range(0, 1_000_000_000)] decimal? MinPrice = null,
    [FromQuery(Name = "maxPrice")][property: Range(0, 1_000_000_000)] decimal? MaxPrice = null,
    [FromQuery(Name = "minArea")][property: Range(0, 100_000)] decimal? MinArea = null,
    [FromQuery(Name = "maxArea")][property: Range(0, 100_000)] decimal? MaxArea = null,
    [FromQuery(Name = "minRooms")][property: Range(0, 100)] int? MinRooms = null,
    [FromQuery(Name = "maxRooms")][property: Range(0, 100)] int? MaxRooms = null,
    [FromQuery(Name = "market")][property: AllowedValues(null, "primary", "secondary")] string? Market = null,
    [FromQuery(Name = "balcony")] bool? Balcony = null,
    [FromQuery(Name = "parking")] bool? Parking = null,
    [FromQuery(Name = "elevator")] bool? Elevator = null,
    [FromQuery(Name = "maxFee")][property: Range(0, 100_000)] decimal? MaxFee = null,
    [FromQuery(Name = "sort")][property: AllowedValues(null, "relevance", "newest", "priceAsc", "priceDesc", "pricePerM2Asc", "areaDesc")] string? Sort = null,
    [FromQuery(Name = "page")][property: Range(1, int.MaxValue / ListingQuery.MaxPageSize)] int Page = 1,
    [FromQuery(Name = "pageSize")][property: Range(1, ListingQuery.MaxPageSize)] int PageSize = 20) : IValidatableObject
{
    /// <summary>Largest allowed page size.</summary>
    public const int MaxPageSize = 100;

    /// <summary>The market filter, or null when not given.</summary>
    internal Market? MarketFilter() => Market is null ? null : Enum.Parse<Market>(Market, ignoreCase: true);

    /// <summary>The requested sort order, or null when not given.</summary>
    internal ListingSort? SortOrder() => Sort is null ? null : Enum.Parse<ListingSort>(Sort, ignoreCase: true);

    /// <inheritdoc />
    public IEnumerable<ValidationResult> Validate(ValidationContext validationContext)
    {
        if (MinPrice > MaxPrice)
        {
            yield return new("minPrice must not be greater than maxPrice.", [nameof(MinPrice), nameof(MaxPrice)]);
        }

        if (MinArea > MaxArea)
        {
            yield return new("minArea must not be greater than maxArea.", [nameof(MinArea), nameof(MaxArea)]);
        }

        if (MinRooms > MaxRooms)
        {
            yield return new("minRooms must not be greater than maxRooms.", [nameof(MinRooms), nameof(MaxRooms)]);
        }

        if (!string.IsNullOrWhiteSpace(Q) && SearchTerms(Q).Count == 0)
        {
            yield return new("q needs at least one word of two or more letters or digits.", [nameof(Q)]);
        }

        if (SortOrder() == ListingSort.Relevance && string.IsNullOrWhiteSpace(Q))
        {
            yield return new("sort=relevance needs q.", [nameof(Sort), nameof(Q)]);
        }
    }

    /// <summary>Words of the search text that the full-text index can match (two or more letters or digits).</summary>
    internal static IReadOnlyList<string> SearchTerms(string? q) =>
        (q ?? string.Empty)
            .Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries)
            .Select(word => new string(word.Where(char.IsLetterOrDigit).ToArray()))
            .Where(word => word.Length >= 2)
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToList();
}
