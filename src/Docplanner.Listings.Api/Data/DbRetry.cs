using MySqlConnector;

namespace Docplanner.Listings.Api.Data;

/// <summary>
/// Repeats a whole database operation when MySQL aborts it as a deadlock victim or after a lock wait timeout.
/// InnoDB rolls such a transaction back completely, so running it again from the start is safe. The operation must
/// therefore open its own connection and transaction, and must not have other side effects.
/// </summary>
internal static class DbRetry
{
    private const int MaxAttempts = 4;

    /// <summary>Deadlock (1213) and lock wait timeout (1205): MySQL says "try restarting transaction".</summary>
    public static bool IsRetryable(MySqlException exception) =>
        exception.ErrorCode is MySqlErrorCode.LockDeadlock or MySqlErrorCode.LockWaitTimeout;

    public static async Task<T> RunAsync<T>(Func<Task<T>> operation, CancellationToken cancellationToken)
    {
        for (var attempt = 1; ; attempt++)
        {
            try
            {
                return await operation();
            }
            catch (MySqlException exception) when (IsRetryable(exception) && attempt < MaxAttempts)
            {
                // A short random pause, longer each time, so the transactions that collided do not collide again in step.
                await Task.Delay(Random.Shared.Next(10, 40) * attempt, cancellationToken);
            }
        }
    }

    public static Task RunAsync(Func<Task> operation, CancellationToken cancellationToken) =>
        RunAsync(async () =>
        {
            await operation();
            return true;
        }, cancellationToken);
}
