namespace Docplanner.Listings.Api.Accounts;

/// <summary>Users and their sessions.</summary>
public interface IAccountService
{
    /// <summary>Returns the user of a session token, or null when the token is missing, unknown or expired.</summary>
    Task<SessionUser?> FindAsync(string? token, CancellationToken cancellationToken);

    /// <summary>Creates a guest user with a session. Returns the token for the cookie.</summary>
    Task<(SessionUser User, string Token)> CreateGuestAsync(CancellationToken cancellationToken);

    /// <summary>Turns a guest into an account and starts a fresh session. Null when the e-mail is already taken.</summary>
    Task<(SessionUser User, string Token)?> RegisterAsync(SessionUser guest, string? oldToken, Credentials credentials, CancellationToken cancellationToken);

    /// <summary>Checks the credentials and starts a session for that account; the favorites of a guest session are moved to it. Null when they are wrong.</summary>
    Task<(SessionUser User, string Token)?> LoginAsync(SessionUser? current, string? oldToken, Credentials credentials, CancellationToken cancellationToken);

    /// <summary>Ends the session.</summary>
    Task LogoutAsync(string? token, CancellationToken cancellationToken);
}
