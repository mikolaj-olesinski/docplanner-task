using Microsoft.AspNetCore.Http.HttpResults;

namespace Docplanner.Listings.Api.Listings;

/// <summary>HTTP endpoints for browsing offers.</summary>
public static class ListingEndpoints
{
    /// <summary>Maps the <c>/api/listings</c> endpoints.</summary>
    public static void MapListings(this WebApplication app)
    {
        var listings = app.MapGroup("/api/listings").WithTags("Listings");

        listings.MapGet("/", async ([AsParameters] ListingQuery query, IListingService service, CancellationToken cancellationToken) =>
                TypedResults.Ok(await service.SearchAsync(query, cancellationToken)))
            .WithName("SearchListings")
            .WithSummary("Search and filter offers")
            .WithDescription("Returns one page of offers. Combine full-text search (q), filters, sorting and paging; all parameters are optional. Invalid values return 400 with problem details.")
            .ProducesValidationProblem();

        // Registered before /{id} so that "filters" is never read as an id.
        listings.MapGet("/filters", async (IListingService service, CancellationToken cancellationToken) =>
                TypedResults.Ok(await service.GetFiltersAsync(cancellationToken)))
            .WithName("GetListingFilters")
            .WithSummary("Get values for the filter form")
            .WithDescription("Returns available cities and districts, ranges for price, area and room count, and whether extracted amenity or fee data supports filters.");

        listings.MapGet("/map", async ([AsParameters] ListingQuery query, IListingService service, CancellationToken cancellationToken) =>
                TypedResults.Ok(await service.GetMapAsync(query, cancellationToken)))
            .WithName("GetListingMap")
            .WithSummary("Get map points for the offers")
            .WithDescription("Returns a point for every offer with coordinates that matches the same filters as the list (q, city, price and so on). Sort and paging are ignored. Offers without coordinates are left out.")
            .ProducesValidationProblem();

        listings.MapGet("/{id:long}", async Task<Results<Ok<ListingDetail>, ProblemHttpResult>> (long id, IListingService service, CancellationToken cancellationToken) =>
            {
                var listing = await service.GetAsync(id, cancellationToken);
                return listing is null
                    ? TypedResults.Problem(title: "Offer not found", statusCode: StatusCodes.Status404NotFound)
                    : TypedResults.Ok(listing);
            })
            .WithName("GetListing")
            .WithSummary("Get one offer")
            .WithDescription("Returns the full offer, including the description and all photos.")
            .ProducesProblem(StatusCodes.Status404NotFound);
    }
}
