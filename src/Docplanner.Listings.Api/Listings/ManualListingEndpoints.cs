using Docplanner.Listings.Api.Accounts;
using Microsoft.AspNetCore.Http.HttpResults;

namespace Docplanner.Listings.Api.Listings;

internal static class ManualListingEndpoints
{
    public static void MapManualListings(this WebApplication app)
    {
        var own = app.MapGroup("/api/me/listings").WithTags("My Listings")
            .ProducesProblem(StatusCodes.Status401Unauthorized)
            .ProducesProblem(StatusCodes.Status403Forbidden);

        own.MapGet("/", async Task<Results<Ok<IReadOnlyList<OwnListing>>, ProblemHttpResult>> (
            SessionUser user, ManualListingService service, CancellationToken cancellationToken) =>
            user.Email is null ? AccountRequired() : TypedResults.Ok(await service.ListAsync(user.Id, cancellationToken)))
            .WithName("GetMyListings")
            .WithSummary("List offers published by the signed-in account");

        own.MapPost("/", async Task<Results<Created<PublishedListing>, ProblemHttpResult>> (
            SessionUser user, ManualListingInput input, ManualListingService service, CancellationToken cancellationToken) =>
            {
                if (user.Email is null)
                {
                    return AccountRequired();
                }

                var id = await service.CreateAsync(user.Id, input, cancellationToken);
                return TypedResults.Created($"/api/listings/{id}", new PublishedListing(id));
            })
            .WithName("PublishListing")
            .WithSummary("Publish an offer under a public author name")
            .ProducesValidationProblem();

        own.MapPut("/{id:long}", async Task<Results<NoContent, ProblemHttpResult>> (
            long id, SessionUser user, ManualListingInput input, ManualListingService service, CancellationToken cancellationToken) =>
            {
                if (user.Email is null)
                {
                    return AccountRequired();
                }

                return await service.UpdateAsync(user.Id, id, input, cancellationToken)
                    ? TypedResults.NoContent() : OfferNotFound();
            })
            .WithName("UpdateMyListing")
            .WithSummary("Replace the editable fields of an offer owned by the signed-in account")
            .ProducesValidationProblem()
            .ProducesProblem(StatusCodes.Status404NotFound);

        own.MapDelete("/{id:long}", async Task<Results<NoContent, ProblemHttpResult>> (
            long id, SessionUser user, ManualListingService service, CancellationToken cancellationToken) =>
            {
                if (user.Email is null)
                {
                    return AccountRequired();
                }

                return await service.DeleteAsync(user.Id, id, cancellationToken)
                    ? TypedResults.NoContent() : OfferNotFound();
            })
            .WithName("DeleteMyListing")
            .WithSummary("Remove an offer owned by the signed-in account")
            .ProducesProblem(StatusCodes.Status404NotFound);
    }

    private static ProblemHttpResult AccountRequired() =>
        TypedResults.Problem(title: "A registered account is required", statusCode: StatusCodes.Status403Forbidden);

    private static ProblemHttpResult OfferNotFound() =>
        TypedResults.Problem(title: "Offer not found", statusCode: StatusCodes.Status404NotFound);
}
