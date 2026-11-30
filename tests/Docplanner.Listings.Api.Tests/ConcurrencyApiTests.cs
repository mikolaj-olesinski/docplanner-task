using System.Net;
using Docplanner.Listings.Api.Accounts;
using Docplanner.Listings.Api.Listings;

namespace Docplanner.Listings.Api.Tests;

/// <summary>Many requests at once. InnoDB deadlocks are timing dependent, so each test fires a burst and expects every request to succeed.</summary>
public sealed class ConcurrencyApiTests(ApiFixture api) : IClassFixture<ApiFixture>
{
    private async Task<Browser> Guest()
    {
        var browser = api.NewBrowser();
        await browser.Json<Me>(await browser.Post("/api/session"));
        return browser;
    }

    [Fact]
    public async Task Parallel_favorite_requests_of_one_user_all_succeed_and_nothing_is_stored_twice()
    {
        var browser = await Guest();

        var statuses = await Task.WhenAll(Enumerable.Range(0, 120).Select(i => browser.Put($"/api/me/favorites/{i % 6 + 1}").ContinueWith(t => t.Result.StatusCode)));

        Assert.All(statuses, status => Assert.Equal(HttpStatusCode.NoContent, status));
        var stored = await browser.Json<List<ListingSummary>>(await browser.Get("/api/me/favorites"));
        Assert.Equal(new long[] { 1, 2, 3, 4, 5, 6 }, stored.Select(item => item.Id).Order());
    }

    [Fact]
    public async Task Parallel_adds_and_removes_of_one_user_all_succeed()
    {
        var browser = await Guest();

        var statuses = await Task.WhenAll(Enumerable.Range(0, 120).Select(i =>
            (i % 3 == 0 ? browser.Delete($"/api/me/favorites/{i % 6 + 1}") : browser.Put($"/api/me/favorites/{i % 6 + 1}")).ContinueWith(t => t.Result.StatusCode)));

        Assert.All(statuses, status => Assert.Equal(HttpStatusCode.NoContent, status));
    }

    [Fact]
    public async Task Parallel_logins_into_one_account_merge_every_guest_without_errors()
    {
        var email = $"user-{Guid.NewGuid():N}@example.test";
        var owner = await Guest();
        await owner.Put("/api/me/favorites/1");
        await owner.Json<Me>(await owner.Post("/api/auth/register", new Credentials(email, "correct horse")));

        var guests = new List<Browser>();
        for (var i = 0; i < 12; i++)
        {
            var guest = await Guest();
            await guest.Put($"/api/me/favorites/{i % 6 + 1}");
            await guest.Put($"/api/me/favorites/{(i + 1) % 6 + 1}");
            guests.Add(guest);
        }

        var statuses = await Task.WhenAll(guests.Select(guest => guest.Post("/api/auth/login", new Credentials(email, "correct horse")).ContinueWith(t => t.Result.StatusCode)));

        Assert.All(statuses, status => Assert.Equal(HttpStatusCode.OK, status));
        var merged = await owner.Json<List<ListingSummary>>(await owner.Get("/api/me/favorites"));
        Assert.Equal(new long[] { 1, 2, 3, 4, 5, 6 }, merged.Select(item => item.Id).Order());
    }
}
