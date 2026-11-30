using System.ComponentModel.DataAnnotations;
using Docplanner.Listings.Api.Listings;

namespace Docplanner.Listings.Api.Accounts;

/// <summary>Who the browser is. Everyone is a guest until they register.</summary>
/// <param name="Id">User identifier.</param>
/// <param name="Email">E-mail address, or null for a guest.</param>
/// <param name="IsGuest">True until the visitor registers; a guest keeps favorites and chats in this browser only.</param>
public sealed record Me(long Id, string? Email, bool IsGuest);

/// <summary>Credentials for <c>/api/auth/register</c> and <c>/api/auth/login</c>.</summary>
/// <param name="Email">E-mail address; compared without regard to case.</param>
/// <param name="Password">Password, 8 to 128 characters.</param>
public sealed record Credentials(
    [property: Required, EmailAddress, MaxLength(254)] string Email,
    [property: Required, MinLength(8), MaxLength(128)] string Password);

/// <summary>An offer similar to the user's favorites.</summary>
/// <param name="Listing">The offer.</param>
/// <param name="Score">Similarity to the closest favorite, 0 to 12.</param>
/// <param name="SimilarTo">Id of the favorite it resembles most.</param>
/// <param name="Reasons">Why it was recommended, in Polish.</param>
public sealed record Recommendation(ListingSummary Listing, double Score, long SimilarTo, IReadOnlyList<string> Reasons);

/// <summary>The facts the similarity score compares. A missing value scores nothing.</summary>
public sealed record Traits(long Id, string? District, decimal? PricePerM2Pln, decimal? AreaM2, int? Rooms, bool? Balcony, bool? Parking, bool? Elevator);

/// <summary>Raised when an endpoint needs a user and the request has no valid session cookie.</summary>
public sealed class SessionRequiredException : Exception;

/// <summary>The user behind the request's session cookie. Binding fails with <see cref="SessionRequiredException"/> (401) when there is none.</summary>
public sealed record SessionUser(long Id, string? Email)
{
    /// <summary>The public view of the user.</summary>
    public Me ToMe() => new(Id, Email, Email is null);

    /// <summary>Reads the session cookie of the request; used by minimal API parameter binding.</summary>
    public static async ValueTask<SessionUser> BindAsync(HttpContext context)
    {
        var accounts = context.RequestServices.GetRequiredService<IAccountService>();
        return await accounts.FindAsync(SessionCookie.Read(context), context.RequestAborted) ?? throw new SessionRequiredException();
    }
}

/// <summary>Raised when a login is refused because the account has had too many wrong passwords in a row.</summary>
public sealed class TooManyAttemptsException(TimeSpan retryAfter) : Exception
{
    /// <summary>How long until the next attempt is accepted.</summary>
    public TimeSpan RetryAfter { get; } = retryAfter;
}
