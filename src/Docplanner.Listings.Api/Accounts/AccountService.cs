using System.Security.Cryptography;
using Dapper;
using MySqlConnector;

namespace Docplanner.Listings.Api.Accounts;

/// <summary>MySQL implementation of <see cref="IAccountService"/>.</summary>
public sealed class AccountService(MySqlDataSource dataSource) : IAccountService
{
    static AccountService() => DefaultTypeMap.MatchNamesWithUnderscores = true;

    private static string NewToken() => Convert.ToBase64String(RandomNumberGenerator.GetBytes(32)).Replace('+', '-').Replace('/', '_').TrimEnd('=');

    private static string HashToken(string token) => Convert.ToHexStringLower(SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(token)));

    private static string Normalize(string email) => email.Trim().ToLowerInvariant();

    /// <inheritdoc />
    public async Task<SessionUser?> FindAsync(string? token, CancellationToken cancellationToken)
    {
        if (string.IsNullOrEmpty(token) || token.Length > 100)
        {
            return null;
        }

        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        return await connection.QuerySingleOrDefaultAsync<SessionUser>(
            new CommandDefinition(
                "SELECT CAST(u.id AS SIGNED) AS id, u.email FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = @hash AND s.expires_at > UTC_TIMESTAMP(3)",
                new { hash = HashToken(token) },
                cancellationToken: cancellationToken));
    }

    /// <inheritdoc />
    public async Task<(SessionUser User, string Token)> CreateGuestAsync(CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        await using var transaction = await connection.BeginTransactionAsync(cancellationToken);
        var id = await connection.ExecuteScalarAsync<long>(
            new CommandDefinition("INSERT INTO users () VALUES (); SELECT LAST_INSERT_ID();", transaction: transaction, cancellationToken: cancellationToken));
        var token = await StartSessionAsync(connection, transaction, id, cancellationToken);
        await transaction.CommitAsync(cancellationToken);
        return (new SessionUser(id, null), token);
    }

    /// <inheritdoc />
    public async Task<(SessionUser User, string Token)?> RegisterAsync(SessionUser guest, string? oldToken, Credentials credentials, CancellationToken cancellationToken)
    {
        var email = Normalize(credentials.Email);
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        await using var transaction = await connection.BeginTransactionAsync(cancellationToken);
        try
        {
            var changed = await connection.ExecuteAsync(
                new CommandDefinition(
                    "UPDATE users SET email = @email, password_hash = @hash WHERE id = @id AND email IS NULL",
                    new { email, hash = Passwords.Hash(credentials.Password), id = guest.Id },
                    transaction,
                    cancellationToken: cancellationToken));
            if (changed == 0)
            {
                return null; // the session already belongs to an account
            }

            // A new token after the privilege change, so a token that leaked while the user was a guest is useless.
            await EndSessionAsync(connection, transaction, oldToken, cancellationToken);
            var token = await StartSessionAsync(connection, transaction, guest.Id, cancellationToken);
            await transaction.CommitAsync(cancellationToken);
            return (new SessionUser(guest.Id, email), token);
        }
        catch (MySqlException e) when (e.ErrorCode == MySqlErrorCode.DuplicateKeyEntry)
        {
            return null;
        }
    }

    /// <inheritdoc />
    public async Task<(SessionUser User, string Token)?> LoginAsync(SessionUser? current, string? oldToken, Credentials credentials, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var account = await connection.QuerySingleOrDefaultAsync<AccountRow>(
            new CommandDefinition("SELECT CAST(id AS SIGNED) AS id, email, password_hash FROM users WHERE email = @email", new { email = Normalize(credentials.Email) }, cancellationToken: cancellationToken));
        if (!Passwords.Verify(credentials.Password, account?.PasswordHash) || account is null)
        {
            return null;
        }

        await using var transaction = await connection.BeginTransactionAsync(cancellationToken);
        await EndSessionAsync(connection, transaction, oldToken, cancellationToken);
        if (current is { Email: null } guest && guest.Id != account.Id)
        {
            // The guest's favorites join the account's; the empty guest user goes away (its sessions and favorites cascade).
            await connection.ExecuteAsync(
                new CommandDefinition(
                    """
                    INSERT IGNORE INTO favorites (user_id, listing_id, created_at)
                    SELECT @account, listing_id, created_at FROM favorites WHERE user_id = @guest;
                    DELETE FROM users WHERE id = @guest AND email IS NULL;
                    """,
                    new { account = account.Id, guest = guest.Id },
                    transaction,
                    cancellationToken: cancellationToken));
        }

        var token = await StartSessionAsync(connection, transaction, account.Id, cancellationToken);
        await transaction.CommitAsync(cancellationToken);
        return (new SessionUser(account.Id, account.Email), token);
    }

    /// <inheritdoc />
    public async Task LogoutAsync(string? token, CancellationToken cancellationToken)
    {
        if (string.IsNullOrEmpty(token))
        {
            return;
        }

        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        await connection.ExecuteAsync(new CommandDefinition("DELETE FROM sessions WHERE token_hash = @hash", new { hash = HashToken(token) }, cancellationToken: cancellationToken));
    }

    private static async Task<string> StartSessionAsync(MySqlConnection connection, MySqlTransaction transaction, long userId, CancellationToken cancellationToken)
    {
        var token = NewToken();
        await connection.ExecuteAsync(
            new CommandDefinition(
                "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (@hash, @userId, UTC_TIMESTAMP(3) + INTERVAL @seconds SECOND)",
                new { hash = HashToken(token), userId, seconds = (int)SessionCookie.Lifetime.TotalSeconds },
                transaction,
                cancellationToken: cancellationToken));
        // Expired sessions are removed whenever a new one starts, so no background job is needed.
        await connection.ExecuteAsync(new CommandDefinition("DELETE FROM sessions WHERE expires_at <= UTC_TIMESTAMP(3)", transaction: transaction, cancellationToken: cancellationToken));
        return token;
    }

    private static Task EndSessionAsync(MySqlConnection connection, MySqlTransaction transaction, string? token, CancellationToken cancellationToken) =>
        string.IsNullOrEmpty(token)
            ? Task.CompletedTask
            : connection.ExecuteAsync(new CommandDefinition("DELETE FROM sessions WHERE token_hash = @hash", new { hash = HashToken(token) }, transaction, cancellationToken: cancellationToken));

    private sealed record AccountRow(long Id, string Email, string PasswordHash);
}
