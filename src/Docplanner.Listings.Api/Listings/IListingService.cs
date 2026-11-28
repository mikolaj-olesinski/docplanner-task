namespace Docplanner.Listings.Api.Listings;

/// <summary>Reads offers imported into the database.</summary>
public interface IListingService
{
    /// <summary>Returns one page of offers matching the query.</summary>
    Task<ListingPage> SearchAsync(ListingQuery query, CancellationToken cancellationToken);

    /// <summary>Returns a map point for every offer with coordinates that matches the filters of the query. Sort and paging are ignored.</summary>
    Task<IReadOnlyList<MapPoint>> GetMapAsync(ListingQuery query, CancellationToken cancellationToken);

    /// <summary>Returns one offer, or null when there is no such offer.</summary>
    Task<ListingDetail?> GetAsync(long id, CancellationToken cancellationToken);

    /// <summary>Returns the values the filter form can offer.</summary>
    Task<ListingFilters> GetFiltersAsync(CancellationToken cancellationToken);
}
