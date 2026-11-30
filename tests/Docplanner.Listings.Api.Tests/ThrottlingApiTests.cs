using System.Net;
using Dapper;
using Docplanner.Listings.Api.Accounts;
using Docplanner.Listings.Api.Data;
using MySqlConnector;

namespace Docplanner.Listings.Api.Tests;

public sealed class ThrottlingApiTests(ApiFixture api) : IClassFixture<ApiFixture>
{
    private static string UniqueEmail() => $"user-{Guid.NewGuid():N}@example.test";

    private async Task<string> RegisteredAccount(string password = "correct horse")
    {
        var email = UniqueEmail();
        var browser = api.NewBrowser();
        await browser.Json<Me>(await browser.Post("/api/session"));
        await browser.Json<Me>(await browser.Post("/api/auth/register", new Credentials(email, password)));
        return email;
    }

    [Fact]
    public async Task Five_wrong_passwords_lock_the_account_even_for_the_right_password_and_leave_other_accounts_alone()
    {
        var email = await RegisteredAccount();
        var other = await RegisteredAccount();
        var attacker = api.NewBrowser();

        for (var i = 0; i < 5; i++)
        {
            Assert.Equal(HttpStatusCode.Unauthorized, (await attacker.Post("/api/auth/login", new Credentials(email, "wrong password"))).StatusCode);
        }

        var locked = await attacker.Post("/api/auth/login", new Credentials(email, "correct horse"));
        Assert.Equal(HttpStatusCode.TooManyRequests, locked.StatusCode);
        Assert.InRange(int.Parse(locked.Headers.GetValues("Retry-After").Single()), 1, 300);
        Assert.Equal(HttpStatusCode.OK, (await api.NewBrowser().Post("/api/auth/login", new Credentials(other, "correct horse"))).StatusCode);
    }

    [Fact]
    public async Task A_successful_login_resets_the_count_and_the_lock_ends()
    {
        var email = await RegisteredAccount();
        var browser = api.NewBrowser();

        for (var round = 0; round < 3; round++)
        {
            for (var i = 0; i < 4; i++)
            {
                Assert.Equal(HttpStatusCode.Unauthorized, (await browser.Post("/api/auth/login", new Credentials(email, "wrong password"))).StatusCode);
            }

            Assert.Equal(HttpStatusCode.OK, (await browser.Post("/api/auth/login", new Credentials(email, "correct horse"))).StatusCode);
        }

        for (var i = 0; i < 5; i++)
        {
            await browser.Post("/api/auth/login", new Credentials(email, "wrong password"));
        }

        Assert.Equal(HttpStatusCode.TooManyRequests, (await browser.Post("/api/auth/login", new Credentials(email, "correct horse"))).StatusCode);
        await using var connection = new MySqlConnection(api.ConnectionString);
        await connection.ExecuteAsync("UPDATE users SET locked_until = UTC_TIMESTAMP(3) - INTERVAL 1 SECOND WHERE email = @email", new { email });
        Assert.Equal(HttpStatusCode.OK, (await browser.Post("/api/auth/login", new Credentials(email, "correct horse"))).StatusCode);
    }

    [Fact]
    public async Task Each_address_may_log_in_only_so_often_and_start_only_so_many_sessions()
    {
        var auth = api.NewBrowser(("RateLimits:AuthPerMinute", "3"));
        var statuses = new List<HttpStatusCode>();
        for (var i = 0; i < 5; i++)
        {
            statuses.Add((await auth.Post("/api/auth/login", new Credentials(UniqueEmail(), "whatever pass"))).StatusCode);
        }

        Assert.Equal([HttpStatusCode.Unauthorized, HttpStatusCode.Unauthorized, HttpStatusCode.Unauthorized, HttpStatusCode.TooManyRequests, HttpStatusCode.TooManyRequests], statuses);

        var sessions = api.NewBrowser(("RateLimits:SessionPerMinute", "2"));
        Assert.Equal(HttpStatusCode.OK, (await sessions.Post("/api/session")).StatusCode);
        Assert.Equal(HttpStatusCode.OK, (await sessions.Post("/api/session")).StatusCode);
        var limited = await sessions.Post("/api/session");
        Assert.Equal(HttpStatusCode.TooManyRequests, limited.StatusCode);
        Assert.True(limited.Headers.Contains("Retry-After"));
    }

    [Fact]
    public async Task The_limit_counts_the_visitor_behind_the_proxy_not_the_proxy()
    {
        var browser = api.NewBrowser(("RateLimits:SessionPerMinute", "1"));

        Assert.Equal(HttpStatusCode.OK, (await browser.Post("/api/session", forwardedFor: "203.0.113.7")).StatusCode);
        Assert.Equal(HttpStatusCode.OK, (await browser.Post("/api/session", forwardedFor: "203.0.113.8")).StatusCode);
        Assert.Equal(HttpStatusCode.TooManyRequests, (await browser.Post("/api/session", forwardedFor: "203.0.113.7")).StatusCode);
    }

    [Fact]
    public async Task Cleanup_removes_expired_sessions_and_abandoned_guests_but_never_accounts()
    {
        var guest = api.NewBrowser();
        var guestId = (await guest.Json<Me>(await guest.Post("/api/session"))).Id;
        var live = api.NewBrowser();
        var liveId = (await live.Json<Me>(await live.Post("/api/session"))).Id;
        var email = await RegisteredAccount();
        await using var connection = new MySqlConnection(api.ConnectionString);
        var accountId = await connection.ExecuteScalarAsync<long>("SELECT id FROM users WHERE email = @email", new { email });
        await connection.ExecuteAsync("UPDATE sessions SET expires_at = UTC_TIMESTAMP(3) - INTERVAL 1 DAY WHERE user_id IN (@guestId, @accountId)", new { guestId, accountId });

        await using var dataSource = new MySqlDataSourceBuilder(api.ConnectionString).Build();
        await SessionCleanup.RunOnceAsync(dataSource, CancellationToken.None);

        Assert.Equal(0, await connection.ExecuteScalarAsync<int>("SELECT COUNT(*) FROM users WHERE id = @guestId", new { guestId }));
        Assert.Equal(1, await connection.ExecuteScalarAsync<int>("SELECT COUNT(*) FROM users WHERE id = @accountId", new { accountId }));
        Assert.Equal(1, await connection.ExecuteScalarAsync<int>("SELECT COUNT(*) FROM users WHERE id = @liveId", new { liveId }));
        Assert.Equal(0, await connection.ExecuteScalarAsync<int>("SELECT COUNT(*) FROM sessions WHERE user_id = @accountId", new { accountId }));
        Assert.Equal(HttpStatusCode.OK, (await live.Get("/api/me")).StatusCode);
    }

    [Fact]
    public async Task Recommendations_work_with_the_shared_cache_switched_on()
    {
        var browser = api.NewBrowser(("Recommendations:TraitsCacheSeconds", "60"));
        await browser.Json<Me>(await browser.Post("/api/session"));
        await browser.Put("/api/me/favorites/1");

        var first = await browser.Json<List<Recommendation>>(await browser.Get("/api/me/recommendations"));
        var second = await browser.Json<List<Recommendation>>(await browser.Get("/api/me/recommendations"));

        Assert.Equal(new long[] { 5, 6, 3, 2, 4 }, first.Select(item => item.Listing.Id));
        Assert.Equal(first.Select(item => item.Listing.Id), second.Select(item => item.Listing.Id));
    }
}
