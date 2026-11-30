using System.Security.Cryptography;
using Dapper;
using Docplanner.Listings.Api.Data;
using MySqlConnector;

namespace Docplanner.Listings.Api.Accounts;

/// <summary>MySQL implementation of <see cref="IAccountService"/>.</summary>
public sealed class AccountService(MySqlDataSource dataSource) : IAccountService
{
    // After this many wrong passwords in a row the account refuses logins for LockDuration. The lock lives in the
    // users row, so every API instance sees it. A success resets the count.
    private const int MaxFailedLogins = 5;
    private static readonly TimeSpan LockDuration = TimeSpan.FromMinutes(5);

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
    public Task<(SessionUser User, string Token)> CreateGuestAsync(CancellationToken cancellationToken) =>
        DbRetry.RunAsync(async () =>
        {
            await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
            await using var transaction = await connection.BeginTransactionAsync(cancellationToken);
            var id = await connection.ExecuteScalarAsync<long>(
                new CommandDefinition("INSERT INTO users () VALUES (); SELECT LAST_INSERT_ID();", transaction: transaction, cancellationToken: cancellationToken));
            var token = await StartSessionAsync(connection, transaction, id, cancellationToken);
            await transaction.CommitAsync(cancellationToken);
            return (new SessionUser(id, null), token);
        }, cancellationToken);

    /// <inheritdoc />
    public Task<(SessionUser User, string Token)?> RegisterAsync(SessionUser guest, string? oldToken, Credentials credentials, CancellationToken cancellationToken)
    {
        var email = Normalize(credentials.Email);
        // The slow hash is computed before a connection is taken, so it never holds one from the pool.
        var hash = Passwords.Hash(credentials.Password);
        return DbRetry.RunAsync(async () =>
        {
            await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
            await using var transaction = await connection.BeginTransactionAsync(cancellationToken);
            try
            {
                var changed = await connection.ExecuteAsync(
                    new CommandDefinition(
                        "UPDATE users SET email = @email, password_hash = @hash WHERE id = @id AND email IS NULL",
                        new { email, hash, id = guest.Id },
                        transaction,
                        cancellationToken: cancellationToken));
                if (changed == 0)
                {
                    return ((SessionUser User, string Token)?)null; // the session already belongs to an account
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
        }, cancellationToken);
    }

    /// <inheritdoc />
    public async Task<(SessionUser User, string Token)?> LoginAsync(SessionUser? current, string? oldToken, Credentials credentials, CancellationToken cancellationToken)
    {
        AccountRow? account;
        await using (var connection = await dataSource.OpenConnectionAsync(cancellationToken))
        {
            account = await connection.QuerySingleOrDefaultAsync<AccountRow>(
                new CommandDefinition(
                    """
                    SELECT CAST(id AS SIGNED) AS id, email, password_hash,
                           CAST(GREATEST(0, TIMESTAMPDIFF(SECOND, UTC_TIMESTAMP(3), locked_until)) AS SIGNED) AS lock_seconds
                    FROM users WHERE email = @email
                    """,
                    new { email = Normalize(credentials.Email) },
                    cancellationToken: cancellationToken));
        }

        // Checked before the password: a locked account costs one cheap query, not a 600,000-round hash.
        if (account is { LockSeconds: > 0 })
        {
            throw new TooManyAttemptsException(TimeSpan.FromSeconds(account.LockSeconds));
        }

        if (!Passwords.Verify(credentials.Password, account?.PasswordHash) || account is null)
        {
            if (account is not null)
            {
                await RecordFailureAsync(account.Id, cancellationToken);
            }

            return null;
        }

        return await DbRetry.RunAsync(() => SwitchSessionAsync(account, current, oldToken, cancellationToken), cancellationToken);
    }

    /// <summary>Counts a wrong password and, from the fifth in a row, locks the account for a few minutes.</summary>
    private async Task RecordFailureAsync(long accountId, CancellationToken cancellationToken)
    {
        await DbRetry.RunAsync(async () =>
        {
            await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
            // In a single-table UPDATE the assignments run left to right, so locked_until sees the new count.
            await connection.ExecuteAsync(
                new CommandDefinition(
                    """
                    UPDATE users SET failed_logins = LEAST(failed_logins + 1, 250),
                        locked_until = IF(failed_logins >= @max, UTC_TIMESTAMP(3) + INTERVAL @seconds SECOND, locked_until)
                    WHERE id = @id
                    """,
                    new { id = accountId, max = MaxFailedLogins, seconds = (int)LockDuration.TotalSeconds },
                    cancellationToken: cancellationToken));
        }, cancellationToken);
    }

    private async Task<(SessionUser User, string Token)?> SwitchSessionAsync(AccountRow account, SessionUser? current, string? oldToken, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        await using var transaction = await connection.BeginTransactionAsync(cancellationToken);
        var guest = current is { Email: null } && current.Id != account.Id ? current : null;

        // The user rows involved are locked first, always in ascending id order. Two logins into one account, or a
        // login and a favorite being added, then wait for each other in a line and can never wait in a circle.
        var ids = guest is null ? new[] { account.Id } : new[] { account.Id, guest.Id }.Order().ToArray();
        await connection.ExecuteAsync(
            new CommandDefinition("SELECT id FROM users WHERE id IN @ids ORDER BY id FOR UPDATE", new { ids }, transaction, cancellationToken: cancellationToken));

        await connection.ExecuteAsync(
            new CommandDefinition("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = @id AND (failed_logins > 0 OR locked_until IS NOT NULL)", new { id = account.Id }, transaction, cancellationToken: cancellationToken));
        await EndSessionAsync(connection, transaction, oldToken, cancellationToken);
        if (guest is not null)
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
    public Task LogoutAsync(string? token, CancellationToken cancellationToken)
    {
        if (string.IsNullOrEmpty(token))
        {
            return Task.CompletedTask;
        }

        return DbRetry.RunAsync(async () =>
        {
            await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
            await connection.ExecuteAsync(new CommandDefinition("DELETE FROM sessions WHERE token_hash = @hash", new { hash = HashToken(token) }, cancellationToken: cancellationToken));
        }, cancellationToken);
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
        return token;
    }

    private static Task EndSessionAsync(MySqlConnection connection, MySqlTransaction transaction, string? token, CancellationToken cancellationToken) =>
        string.IsNullOrEmpty(token)
            ? Task.CompletedTask
            : connection.ExecuteAsync(new CommandDefinition("DELETE FROM sessions WHERE token_hash = @hash", new { hash = HashToken(token) }, transaction, cancellationToken: cancellationToken));

    private sealed record AccountRow(long Id, string Email, string PasswordHash, long LockSeconds);
}
