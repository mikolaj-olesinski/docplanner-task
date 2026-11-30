namespace Docplanner.Listings.Api.Listings;

/// <summary>Whether the flat is sold by a developer or on the resale market.</summary>
public enum Market
{
    /// <summary>New flat sold by a developer.</summary>
    Primary,

    /// <summary>Resale flat.</summary>
    Secondary,
}

/// <summary>Who published the offer.</summary>
public enum AdvertiserType
{
    /// <summary>A private person.</summary>
    Private,

    /// <summary>An agency or developer.</summary>
    Business,
}

/// <summary>State of the flat as described in the offer.</summary>
public enum PropertyCondition
{
    /// <summary>Needs renovation.</summary>
    ToRenovate,

    /// <summary>Good condition, can be lived in as it is.</summary>
    Good,

    /// <summary>Recently renovated.</summary>
    Renovated,

    /// <summary>New, usually in the developer's standard.</summary>
    New,
}

/// <summary>Sort order of the listing page.</summary>
public enum ListingSort
{
    /// <summary>Best text match first. Only meaningful with <c>q</c>; without it the order is <c>newest</c>.</summary>
    Relevance,

    /// <summary>Most recently published first.</summary>
    Newest,

    /// <summary>Cheapest first. Offers without a price come last.</summary>
    PriceAsc,

    /// <summary>Most expensive first. Offers without a price come last.</summary>
    PriceDesc,

    /// <summary>Lowest price per square metre first. Offers without it come last.</summary>
    PricePerM2Asc,

    /// <summary>Largest area first. Offers without an area come last.</summary>
    AreaDesc,
}

/// <summary>A photo of an offer. A photo always has a <c>url</c> the browser can load directly.</summary>
/// <param name="Url">Address to display: the locally stored copy when there is one (a path on this API, e.g. <c>/api/photos/otodom/123/0.jpg</c>), otherwise the portal CDN address.</param>
/// <param name="SourceUrl">Original portal CDN address.</param>
public sealed record Photo(string Url, string SourceUrl);

/// <summary>An offer as shown on the listing page.</summary>
/// <param name="Id">Stable offer identifier, used by <c>/api/listings/{id}</c>.</param>
/// <param name="Title">Offer title.</param>
/// <param name="City">City, when known.</param>
/// <param name="District">District, when known.</param>
/// <param name="PricePln">Asking price in PLN, when known.</param>
/// <param name="PricePerM2Pln">Price per square metre in PLN, when known.</param>
/// <param name="AreaM2">Usable area in square metres, when known.</param>
/// <param name="Rooms">Number of rooms, when known.</param>
/// <param name="Floor">Floor, 0 is the ground floor, when known.</param>
/// <param name="Market">Primary or secondary market, when known.</param>
/// <param name="PublishedAt">Publication time at the portal (UTC), when known.</param>
/// <param name="MainPhoto">Main photo, or null when the offer has no photos.</param>
/// <param name="AuthorName">Public name of the user who published the offer, or null for imported offers.</param>
public sealed record ListingSummary(
    long Id,
    string Title,
    string? City,
    string? District,
    decimal? PricePln,
    decimal? PricePerM2Pln,
    decimal? AreaM2,
    int? Rooms,
    int? Floor,
    Market? Market,
    DateTimeOffset? PublishedAt,
    Photo? MainPhoto,
    string? AuthorName);

/// <summary>An offer's place on the map.</summary>
/// <param name="Id">Offer identifier, used by <c>/api/listings/{id}</c>.</param>
/// <param name="Title">Offer title.</param>
/// <param name="Latitude">Latitude in degrees.</param>
/// <param name="Longitude">Longitude in degrees.</param>
/// <param name="PricePln">Asking price in PLN, when known.</param>
/// <param name="AreaM2">Usable area in square metres, when known.</param>
/// <param name="Rooms">Number of rooms, when known.</param>
public sealed record MapPoint(long Id, string Title, decimal Latitude, decimal Longitude, decimal? PricePln, decimal? AreaM2, int? Rooms);

/// <summary>One page of offers.</summary>
/// <param name="Items">Offers on this page, in the requested order.</param>
/// <param name="Page">Page number, starting at 1.</param>
/// <param name="PageSize">Requested page size.</param>
/// <param name="TotalItems">Number of offers matching the filters, across all pages.</param>
/// <param name="TotalPages">Number of pages. 0 when nothing matches.</param>
public sealed record ListingPage(
    IReadOnlyList<ListingSummary> Items,
    int Page,
    int PageSize,
    int TotalItems,
    int TotalPages);

/// <summary>One row of the "key features" table.</summary>
/// <param name="Label">Feature name, e.g. <c>Balkon</c>.</param>
/// <param name="Value">Feature value, e.g. <c>tak, południowy</c>.</param>
public sealed record Highlight(string Label, string Value);

/// <summary>Facts a language model read from the description. A fact the text does not state is <c>null</c>, which is not the same as "no".</summary>
/// <param name="Balcony">Has a balcony, loggia or terrace.</param>
/// <param name="Parking">Has a garage or parking space.</param>
/// <param name="Elevator">The building has an elevator.</param>
/// <param name="MonthlyFeePln">Monthly building fee in PLN.</param>
/// <param name="Condition">State of the flat.</param>
/// <param name="Highlights">Rows of the "key features" table.</param>
public sealed record ListingFeatures(
    bool? Balcony,
    bool? Parking,
    bool? Elevator,
    decimal? MonthlyFeePln,
    PropertyCondition? Condition,
    IReadOnlyList<Highlight> Highlights);

/// <summary>An offer with everything the detail page shows.</summary>
/// <param name="Id">Stable offer identifier.</param>
/// <param name="Title">Offer title.</param>
/// <param name="Description">Full description text, when the portal gave one.</param>
/// <param name="City">City, when known.</param>
/// <param name="District">District, when known.</param>
/// <param name="Latitude">Latitude in degrees, when known.</param>
/// <param name="Longitude">Longitude in degrees, when known.</param>
/// <param name="PricePln">Asking price in PLN, when known.</param>
/// <param name="PricePerM2Pln">Price per square metre in PLN, when known.</param>
/// <param name="AreaM2">Usable area in square metres, when known.</param>
/// <param name="Rooms">Number of rooms, when known.</param>
/// <param name="Floor">Floor, 0 is the ground floor, when known.</param>
/// <param name="Market">Primary or secondary market, when known.</param>
/// <param name="AdvertiserType">Private person or business, when known.</param>
/// <param name="Source">Source of the offer, e.g. <c>otodom</c>, <c>olx</c>, or <c>manual</c>.</param>
/// <param name="SourceUrl">Address at the portal, or null for an offer published here.</param>
/// <param name="PublishedAt">Publication time at the portal (UTC), when known.</param>
/// <param name="FirstSeenAt">When the offer was first imported (UTC).</param>
/// <param name="UpdatedAt">When the offer was last updated by an import (UTC).</param>
/// <param name="MainPhoto">Main photo, or null when the offer has no photos.</param>
/// <param name="Photos">All photos in display order; the first one is the main photo.</param>
/// <param name="DescriptionMarkdown">The description with Markdown formatting and the same words, or null when it has not been processed or the model changed the wording.</param>
/// <param name="Features">Facts extracted from the description, or null when the offer has not been processed.</param>
/// <param name="AuthorName">Public name of the user who published the offer, or null for imported offers.</param>
public sealed record ListingDetail(
    long Id,
    string Title,
    string? Description,
    string? City,
    string? District,
    decimal? Latitude,
    decimal? Longitude,
    decimal? PricePln,
    decimal? PricePerM2Pln,
    decimal? AreaM2,
    int? Rooms,
    int? Floor,
    Market? Market,
    AdvertiserType? AdvertiserType,
    string Source,
    string? SourceUrl,
    DateTimeOffset? PublishedAt,
    DateTimeOffset FirstSeenAt,
    DateTimeOffset UpdatedAt,
    Photo? MainPhoto,
    IReadOnlyList<Photo> Photos,
    string? DescriptionMarkdown,
    ListingFeatures? Features,
    string? AuthorName);

/// <summary>Values the filter form can offer.</summary>
/// <param name="Cities">Cities that have offers, alphabetically.</param>
/// <param name="Districts">Districts that have offers, alphabetically, with their city.</param>
/// <param name="PricePln">Lowest and highest known price.</param>
/// <param name="AreaM2">Smallest and largest known area.</param>
/// <param name="Rooms">Fewest and most known rooms.</param>
/// <param name="HasAmenityFilters">Whether any processed offer has an extracted balcony, parking, elevator or monthly fee that buyers can filter for.</param>
public sealed record ListingFilters(
    IReadOnlyList<string> Cities,
    IReadOnlyList<DistrictOption> Districts,
    Range<decimal> PricePln,
    Range<decimal> AreaM2,
    Range<int> Rooms,
    bool HasAmenityFilters);

/// <summary>A district and the city it belongs to.</summary>
/// <param name="City">City name.</param>
/// <param name="District">District name.</param>
public sealed record DistrictOption(string City, string District);

/// <summary>An inclusive range. Both ends are null when no offer has the value.</summary>
/// <param name="Min">Lowest value.</param>
/// <param name="Max">Highest value.</param>
public sealed record Range<T>(T? Min, T? Max) where T : struct;
