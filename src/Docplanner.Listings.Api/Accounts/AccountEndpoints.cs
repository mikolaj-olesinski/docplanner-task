using Docplanner.Listings.Api.Listings;
using Microsoft.AspNetCore.Http.HttpResults;

namespace Docplanner.Listings.Api.Accounts;

/// <summary>HTTP endpoints for the session, accounts, favorites and recommendations.</summary>
public static class AccountEndpoints
{
    /// <summary>Maps <c>/api/session</c>, <c>/api/auth/*</c> and <c>/api/me/*</c>.</summary>
    public static void MapAccounts(this WebApplication app)
    {
        app.MapPost("/api/session", async (HttpContext http, IAccountService accounts, CancellationToken cancellationToken) =>
            {
                var user = await accounts.FindAsync(SessionCookie.Read(http), cancellationToken);
                if (user is null)
                {
                    var guest = await accounts.CreateGuestAsync(cancellationToken);
                    SessionCookie.Write(http, guest.Token);
                    user = guest.User;
                }

                return TypedResults.Ok(user.ToMe());
            })
            .WithTags("Session")
            .RequireRateLimiting(RateLimitPolicies.Session)
            .ProducesProblem(StatusCodes.Status429TooManyRequests)
            .WithName("StartSession")
            .WithSummary("Start or resume the browser's session")
            .WithDescription("Returns the user of the session cookie. When the request has no valid cookie, creates an anonymous guest and sets the httpOnly `listings_session` cookie. Call it once when the app starts.");

        var auth = app.MapGroup("/api/auth").WithTags("Session").RequireRateLimiting(RateLimitPolicies.Auth).ProducesProblem(StatusCodes.Status429TooManyRequests);

        auth.MapPost("/register", async Task<Results<Ok<Me>, ProblemHttpResult>> (Credentials credentials, SessionUser user, HttpContext http, IAccountService accounts, CancellationToken cancellationToken) =>
            {
                if (user.Email is not null)
                {
                    return TypedResults.Problem(title: "Already signed in", detail: "Log out before registering another account.", statusCode: StatusCodes.Status409Conflict);
                }

                var created = await accounts.RegisterAsync(user, SessionCookie.Read(http), credentials, cancellationToken);
                if (created is null)
                {
                    return TypedResults.Problem(title: "E-mail already registered", detail: "An account with this e-mail exists. Log in instead.", statusCode: StatusCodes.Status409Conflict);
                }

                SessionCookie.Write(http, created.Value.Token);
                return TypedResults.Ok(created.Value.User.ToMe());
            })
            .WithName("Register")
            .WithSummary("Turn the guest into an account")
            .WithDescription("Sets the e-mail and password of the current guest, so its favorites and chats stay with the account, and starts a fresh session. Needs the session cookie (`POST /api/session` first).")
            .ProducesValidationProblem()
            .ProducesProblem(StatusCodes.Status401Unauthorized)
            .ProducesProblem(StatusCodes.Status409Conflict);

        auth.MapPost("/login", async Task<Results<Ok<Me>, ProblemHttpResult>> (Credentials credentials, HttpContext http, IAccountService accounts, CancellationToken cancellationToken) =>
            {
                var token = SessionCookie.Read(http);
                var created = await accounts.LoginAsync(await accounts.FindAsync(token, cancellationToken), token, credentials, cancellationToken);
                if (created is null)
                {
                    return TypedResults.Problem(title: "Wrong e-mail or password", statusCode: StatusCodes.Status401Unauthorized);
                }

                SessionCookie.Write(http, created.Value.Token);
                return TypedResults.Ok(created.Value.User.ToMe());
            })
            .WithName("Login")
            .WithSummary("Log in to an account")
            .WithDescription("Starts a session for the account. Favorites of the guest session in use are added to the account's. After five wrong passwords in a row the account answers 429 with `Retry-After` for five minutes; each address may also make only a few calls a minute.")
            .ProducesValidationProblem()
            .ProducesProblem(StatusCodes.Status401Unauthorized);

        auth.MapPost("/logout", async (HttpContext http, IAccountService accounts, CancellationToken cancellationToken) =>
            {
                await accounts.LogoutAsync(SessionCookie.Read(http), cancellationToken);
                SessionCookie.Clear(http);
                return TypedResults.NoContent();
            })
            .WithName("Logout")
            .WithSummary("End the session")
            .WithDescription("Deletes the session and the cookie. Call `POST /api/session` afterwards to get a new guest.");

        var me = app.MapGroup("/api/me").WithTags("Account");

        me.MapGet("/", (SessionUser user) => TypedResults.Ok(user.ToMe()))
            .WithName("GetMe")
            .WithSummary("Get the current user")
            .WithDescription("Returns the user of the session cookie. Other services use it to check who a request comes from.")
            .ProducesProblem(StatusCodes.Status401Unauthorized);

        me.MapGet("/favorites", async (SessionUser user, FavoriteService favorites, CancellationToken cancellationToken) =>
                TypedResults.Ok(await favorites.ListAsync(user.Id, cancellationToken)))
            .WithName("ListFavorites")
            .WithSummary("List favorite offers")
            .WithDescription("Returns the user's favorite offers, most recently added first (at most 500).")
            .ProducesProblem(StatusCodes.Status401Unauthorized);

        me.MapPut("/favorites/{listingId:long}", async Task<Results<NoContent, ProblemHttpResult>> (long listingId, SessionUser user, FavoriteService favorites, CancellationToken cancellationToken) =>
                await favorites.AddAsync(user.Id, listingId, cancellationToken)
                    ? TypedResults.NoContent()
                    : TypedResults.Problem(title: "Offer not found", statusCode: StatusCodes.Status404NotFound))
            .WithName("AddFavorite")
            .WithSummary("Add a favorite")
            .WithDescription("Adds the offer to the favorites. Adding it again changes nothing.")
            .ProducesProblem(StatusCodes.Status401Unauthorized)
            .ProducesProblem(StatusCodes.Status404NotFound);

        me.MapDelete("/favorites/{listingId:long}", async (long listingId, SessionUser user, FavoriteService favorites, CancellationToken cancellationToken) =>
            {
                await favorites.RemoveAsync(user.Id, listingId, cancellationToken);
                return TypedResults.NoContent();
            })
            .WithName("RemoveFavorite")
            .WithSummary("Remove a favorite")
            .WithDescription("Removes the offer from the favorites. Removing one that is not a favorite changes nothing.")
            .ProducesProblem(StatusCodes.Status401Unauthorized);

        me.MapGet("/recommendations", async (SessionUser user, FavoriteService favorites, CancellationToken cancellationToken) =>
                TypedResults.Ok(await favorites.RecommendAsync(user.Id, cancellationToken)))
            .WithName("GetRecommendations")
            .WithSummary("Get offers similar to the favorites")
            .WithDescription("Scores every other offer against each of the twenty newest favorites (district, price per m², area, rooms, shared balcony, parking and elevator) and returns the best eight with the reasons. Empty when there are no favorites.")
            .ProducesProblem(StatusCodes.Status401Unauthorized);
    }
}
