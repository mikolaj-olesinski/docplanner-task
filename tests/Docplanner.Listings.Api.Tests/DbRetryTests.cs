using Docplanner.Listings.Api.Data;
using MySqlConnector;

namespace Docplanner.Listings.Api.Tests;

public sealed class DbRetryTests
{
    // MySqlConnector builds its exceptions internally, so the test reaches the constructor by reflection.
    private static MySqlException Failure(MySqlErrorCode code)
    {
        var constructor = typeof(MySqlException)
            .GetConstructors(System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic)
            .First(c => c.GetParameters() is [{ ParameterType: var first }, { ParameterType: var second }, ..] && first == typeof(MySqlErrorCode) && second == typeof(string));
        var arguments = constructor.GetParameters().Select((parameter, index) => index switch { 0 => code, 1 => "simulated", _ => parameter.HasDefaultValue ? parameter.DefaultValue : null }).ToArray();
        return (MySqlException)constructor.Invoke(arguments);
    }

    [Fact]
    public async Task A_deadlock_is_retried_until_the_operation_succeeds()
    {
        var calls = 0;

        var result = await DbRetry.RunAsync(() =>
        {
            calls++;
            return calls < 3 ? throw Failure(MySqlErrorCode.LockDeadlock) : Task.FromResult("done");
        }, CancellationToken.None);

        Assert.Equal("done", result);
        Assert.Equal(3, calls);
    }

    [Fact]
    public async Task A_lock_wait_timeout_is_retried_too_but_only_a_few_times()
    {
        var calls = 0;

        await Assert.ThrowsAsync<MySqlException>(() => DbRetry.RunAsync<int>(() =>
        {
            calls++;
            throw Failure(MySqlErrorCode.LockWaitTimeout);
        }, CancellationToken.None));

        Assert.Equal(4, calls);
    }

    [Fact]
    public async Task Other_database_errors_are_not_retried()
    {
        var calls = 0;

        await Assert.ThrowsAsync<MySqlException>(() => DbRetry.RunAsync<int>(() =>
        {
            calls++;
            throw Failure(MySqlErrorCode.DuplicateKeyEntry);
        }, CancellationToken.None));

        Assert.Equal(1, calls);
    }
}
