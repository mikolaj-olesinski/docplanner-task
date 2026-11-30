using System.ComponentModel.DataAnnotations;

namespace Docplanner.Listings.Api.Listings;

/// <summary>The editable fields of a listing published by an account.</summary>
public sealed record ManualListingInput
{
    /// <summary>Public listing title.</summary>
    [Required, MaxLength(255)]
    public string Title { get; init; } = "";

    /// <summary>Public name chosen by the author.</summary>
    [Required, MaxLength(60), RegularExpression(@"[^@\r\n]+")]
    public string AuthorName { get; init; } = "";

    /// <summary>City where the flat is located.</summary>
    [Required, MaxLength(100)]
    public string City { get; init; } = "";

    /// <summary>District, if known.</summary>
    [MaxLength(100)]
    public string? District { get; init; }

    /// <summary>Public description.</summary>
    [MaxLength(6000)]
    public string? Description { get; init; }

    /// <summary>Asking price in PLN.</summary>
    [Range(typeof(decimal), "0.01", "99999999.99", ParseLimitsInInvariantCulture = true)]
    public decimal PricePln { get; init; }

    /// <summary>Usable floor area in square metres.</summary>
    [Range(typeof(decimal), "1", "9999.99", ParseLimitsInInvariantCulture = true)]
    public decimal AreaM2 { get; init; }

    /// <summary>Number of rooms, if known.</summary>
    [Range(1, 255)]
    public int? Rooms { get; init; }

    /// <summary>Floor number, with 0 for ground floor.</summary>
    [Range(0, 255)]
    public int? Floor { get; init; }

    /// <summary>Primary or secondary market, if known.</summary>
    [EnumDataType(typeof(Market))]
    public Market? Market { get; init; }
}

/// <summary>A published listing in the owner's list.</summary>
public sealed record OwnListing(long Id, string Title);

/// <summary>The identifier of the newly published listing.</summary>
public sealed record PublishedListing(long Id);
