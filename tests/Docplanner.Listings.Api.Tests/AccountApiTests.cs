using System.Net;
using Docplanner.Listings.Api.Accounts;
using Docplanner.Listings.Api.Listings;

namespace Docplanner.Listings.Api.Tests;

public sealed class AccountApiTests(ApiFixture api) : IClassFixture<ApiFixture>
{
    private static readonly Credentials Anna = new("anna@example.test", "correct horse");

    private static string UniqueEmail() => $"user-{Guid.NewGuid():N}@example.test";

    private async Task<(Browser Browser, Me Me)> Guest()
    {
        var browser = api.NewBrowser();
        var me = await browser.Json<Me>(await browser.Post("/api/session"));
        return (browser, me);
    }

    [Fact]
    public async Task A_request_without_a_session_is_refused_with_401()
    {
        var browser = api.NewBrowser();

        Assert.Equal(HttpStatusCode.Unauthorized, (await browser.Get("/api/me")).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await browser.Get("/api/me/favorites")).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await browser.Put("/api/me/favorites/1")).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await browser.Post("/api/auth/register", new Credentials(UniqueEmail(), "longenough"))).StatusCode);
    }

    [Fact]
    public async Task Starting_a_session_creates_a_guest_with_a_hardened_cookie_and_reuses_it_afterwards()
    {
        var (browser, guest) = await Guest();

        Assert.True(guest.IsGuest);
        Assert.Null(guest.Email);
        Assert.Contains("httponly", browser.SetCookieHeader, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("samesite=lax", browser.SetCookieHeader, StringComparison.OrdinalIgnoreCase);
        Assert.Equal(guest, await browser.Json<Me>(await browser.Get("/api/me")));
        Assert.Equal(guest, await browser.Json<Me>(await browser.Post("/api/session")));
    }

    [Fact]
    public async Task An_unknown_cookie_is_not_a_session()
    {
        var browser = api.NewBrowser();
        browser.Cookie = "listings_session=not-a-real-token";

        Assert.Equal(HttpStatusCode.Unauthorized, (await browser.Get("/api/me")).StatusCode);
        Assert.True((await browser.Json<Me>(await browser.Post("/api/session"))).IsGuest); // a fresh guest replaces it
    }

    [Fact]
    public async Task Favorites_can_be_added_twice_listed_newest_first_and_removed()
    {
        var (browser, _) = await Guest();

        Assert.Equal(HttpStatusCode.NoContent, (await browser.Put("/api/me/favorites/1")).StatusCode);
        Assert.Equal(HttpStatusCode.NoContent, (await browser.Put("/api/me/favorites/1")).StatusCode);
        Assert.Equal(HttpStatusCode.NoContent, (await browser.Put("/api/me/favorites/5")).StatusCode);

        var listed = await browser.Json<List<ListingSummary>>(await browser.Get("/api/me/favorites"));
        Assert.Equal(new long[] { 5, 1 }, listed.Select(item => item.Id));
        Assert.Equal("/api/photos/otodom/a1/0.jpg", listed.Single(item => item.Id == 1).MainPhoto?.Url);

        Assert.Equal(HttpStatusCode.NoContent, (await browser.Delete("/api/me/favorites/5")).StatusCode);
        Assert.Equal(HttpStatusCode.NoContent, (await browser.Delete("/api/me/favorites/5")).StatusCode);
        Assert.Equal(new long[] { 1 }, (await browser.Json<List<ListingSummary>>(await browser.Get("/api/me/favorites"))).Select(item => item.Id));
    }

    [Fact]
    public async Task Favoriting_an_unknown_offer_is_404_and_favorites_belong_to_one_user()
    {
        var (first, _) = await Guest();
        var (second, _) = await Guest();

        Assert.Equal(HttpStatusCode.NotFound, (await first.Put("/api/me/favorites/999")).StatusCode);
        await first.Put("/api/me/favorites/2");

        Assert.Empty(await second.Json<List<ListingSummary>>(await second.Get("/api/me/favorites")));
    }

    [Fact]
    public async Task Registering_keeps_the_guest_and_its_favorites_and_replaces_the_session_token()
    {
        var (browser, guest) = await Guest();
        await browser.Put("/api/me/favorites/3");
        var guestCookie = browser.Cookie;
        var credentials = new Credentials(UniqueEmail().ToUpperInvariant(), "longenough");

        var me = await browser.Json<Me>(await browser.Post("/api/auth/register", credentials));

        Assert.Equal(new Me(guest.Id, credentials.Email.ToLowerInvariant(), false), me);
        Assert.NotEqual(guestCookie, browser.Cookie);
        Assert.Equal(new long[] { 3 }, (await browser.Json<List<ListingSummary>>(await browser.Get("/api/me/favorites"))).Select(item => item.Id));

        var replay = api.NewBrowser();
        replay.Cookie = guestCookie; // the cookie from before the privilege change no longer works
        Assert.Equal(HttpStatusCode.Unauthorized, (await replay.Get("/api/me")).StatusCode);
    }

    [Fact]
    public async Task Registering_rejects_a_taken_e_mail_a_bad_e_mail_a_short_password_and_a_second_registration()
    {
        var (first, _) = await Guest();
        var email = UniqueEmail();
        await first.Json<Me>(await first.Post("/api/auth/register", new Credentials(email, "longenough")));

        var (second, _) = await Guest();
        Assert.Equal(HttpStatusCode.Conflict, (await second.Post("/api/auth/register", new Credentials(email.ToUpperInvariant(), "otherpassword"))).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await second.Post("/api/auth/register", new Credentials("not-an-email", "longenough"))).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await second.Post("/api/auth/register", new Credentials(UniqueEmail(), "short"))).StatusCode);
        Assert.Equal(HttpStatusCode.Conflict, (await first.Post("/api/auth/register", new Credentials(UniqueEmail(), "longenough"))).StatusCode);
        Assert.True((await second.Json<Me>(await second.Get("/api/me"))).IsGuest); // the failed attempts changed nothing
    }

    [Fact]
    public async Task Login_checks_the_password_moves_guest_favorites_to_the_account_and_logout_ends_the_session()
    {
        var email = UniqueEmail();
        var (registered, account) = await Guest();
        await registered.Put("/api/me/favorites/1");
        await registered.Json<Me>(await registered.Post("/api/auth/register", Anna with { Email = email }));

        var (other, guest) = await Guest();
        await other.Put("/api/me/favorites/2");
        var guestCookie = other.Cookie;

        Assert.Equal(HttpStatusCode.Unauthorized, (await other.Post("/api/auth/login", Anna with { Email = email, Password = "wrong password" })).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await other.Post("/api/auth/login", Anna with { Email = UniqueEmail() })).StatusCode);
        Assert.Equal(guest, await other.Json<Me>(await other.Get("/api/me"))); // still the guest after the failures

        var me = await other.Json<Me>(await other.Post("/api/auth/login", Anna with { Email = email.ToUpperInvariant() }));
        Assert.Equal(new Me(account.Id, email, false), me);
        Assert.Equal(new long[] { 1, 2 }, (await other.Json<List<ListingSummary>>(await other.Get("/api/me/favorites"))).Select(item => item.Id).Order());
        var abandoned = api.NewBrowser();
        abandoned.Cookie = guestCookie;
        Assert.Equal(HttpStatusCode.Unauthorized, (await abandoned.Get("/api/me")).StatusCode);

        Assert.Equal(HttpStatusCode.NoContent, (await other.Post("/api/auth/logout")).StatusCode);
        Assert.Null(other.Cookie);
        Assert.Equal(HttpStatusCode.Unauthorized, (await other.Get("/api/me")).StatusCode);
    }

    [Fact]
    public async Task Recommendations_are_empty_without_favorites_then_rank_similar_offers_and_skip_the_favorites()
    {
        var (browser, _) = await Guest();
        Assert.Empty(await browser.Json<List<Recommendation>>(await browser.Get("/api/me/recommendations")));

        await browser.Put("/api/me/favorites/1");
        var recommendations = await browser.Json<List<Recommendation>>(await browser.Get("/api/me/recommendations"));

        Assert.Equal(new long[] { 5, 6, 3, 2, 4 }, recommendations.Select(item => item.Listing.Id));
        Assert.All(recommendations, item => Assert.Equal(1, item.SimilarTo));
        Assert.Contains("ta sama dzielnica (Krowodrza)", recommendations[0].Reasons);
        Assert.Contains("oba mają: balkon", recommendations[0].Reasons);
        Assert.True(recommendations[0].Score > recommendations[1].Score);
    }

    [Fact]
    public void Similarity_is_zero_for_unknown_facts_and_twelve_for_a_twin()
    {
        var twin = new Traits(1, "Krowodrza", 12000, 50, 2, true, true, true);
        Assert.Equal(12, Recommender.Similarity(twin, twin with { Id = 2 }).Score);
        Assert.Equal(0, Recommender.Similarity(twin, new Traits(3, null, null, null, null, null, null, null)).Score);
    }

    [Fact]
    public void Passwords_verify_only_the_right_password_and_are_salted()
    {
        var first = Passwords.Hash("secret-one");
        Assert.True(Passwords.Verify("secret-one", first));
        Assert.False(Passwords.Verify("secret-two", first));
        Assert.NotEqual(first, Passwords.Hash("secret-one"));
        Assert.False(Passwords.Verify("secret-one", null));
        Assert.False(Passwords.Verify("secret-one", "garbage"));
    }
}
