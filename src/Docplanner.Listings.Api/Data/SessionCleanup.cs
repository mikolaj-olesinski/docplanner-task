using Dapper;
using MySqlConnector;

namespace Docplanner.Listings.Api.Data;

/// <summary>
/// Removes expired sessions and the guests nobody can sign in as any more. It runs in the background of every API
/// instance, but a MySQL named lock lets only one of them work at a time, so more instances do not mean more deletes.
/// Registered accounts are never removed.
/// </summary>
internal sealed class SessionCleanup(IServiceProvider services, ILogger<SessionCleanup> logger) : BackgroundService
{
    private const string LockName = "listings-session-cleanup";
    private const int BatchSize = 1000;
    private static readonly TimeSpan Interval = TimeSpan.FromMinutes(10);

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var timer = new PeriodicTimer(Interval);
        do
        {
            try
            {
                var (sessions, guests) = await RunOnceAsync(stoppingToken);
                if (sessions + guests > 0)
                {
                    logger.LogInformation("Removed {Sessions} expired sessions and {Guests} abandoned guests.", sessions, guests);
                }
            }
            catch (Exception exception) when (exception is not OperationCanceledException)
            {
                // The database may be down or not configured yet; the next tick tries again.
                logger.LogWarning(exception, "Session cleanup failed.");
            }
        }
        while (await timer.WaitForNextTickAsync(stoppingToken));
    }

    /// <summary>One pass. Deletes in small batches so no single statement locks many rows for long.</summary>
    public static async Task<(int Sessions, int Guests)> RunOnceAsync(MySqlDataSource dataSource, CancellationToken cancellationToken)
    {
        // The named lock belongs to this connection, so it is taken and released on the same one.
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        if (await connection.ExecuteScalarAsync<int?>(new CommandDefinition("SELECT GET_LOCK(@name, 0)", new { name = LockName }, cancellationToken: cancellationToken)) != 1)
        {
            return (0, 0);
        }

        try
        {
            var sessions = await DeleteInBatchesAsync(
                connection, "DELETE FROM sessions WHERE expires_at <= UTC_TIMESTAMP(3) LIMIT @batch", cancellationToken);
            // A guest is created together with its first session, in one transaction, so a guest without any session
            // is one whose sessions have all expired.
            var guests = await DeleteInBatchesAsync(
                connection,
                "DELETE FROM users WHERE email IS NULL AND NOT EXISTS (SELECT 1 FROM sessions WHERE sessions.user_id = users.id) LIMIT @batch",
                cancellationToken);
            return (sessions, guests);
        }
        finally
        {
            await connection.ExecuteAsync(new CommandDefinition("DO RELEASE_LOCK(@name)", new { name = LockName }, cancellationToken: CancellationToken.None));
        }
    }

    private Task<(int Sessions, int Guests)> RunOnceAsync(CancellationToken cancellationToken) =>
        RunOnceAsync(services.GetRequiredService<MySqlDataSource>(), cancellationToken);

    private static async Task<int> DeleteInBatchesAsync(MySqlConnection connection, string sql, CancellationToken cancellationToken)
    {
        var total = 0;
        int deleted;
        do
        {
            deleted = await DbRetry.RunAsync(
                () => connection.ExecuteAsync(new CommandDefinition(sql, new { batch = BatchSize }, cancellationToken: cancellationToken)),
                cancellationToken);
            total += deleted;
        }
        while (deleted == BatchSize);
        return total;
    }
}
