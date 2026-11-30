using System.ComponentModel.DataAnnotations;
using System.Globalization;
using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Docplanner.Listings.Api.Accounts;
using Docplanner.Listings.Api.Listings;

namespace Docplanner.Listings.Api.Tests;

public sealed class ManualListingApiTests(ApiFixture api) : IClassFixture<ApiFixture>
{
    private const string Path = "/api/me/listings";

    [Fact]
    public async Task Published_offer_is_searchable_with_public_author_and_can_be_changed_or_removed_only_by_owner()
    {
        var (owner, email) = await Registered();
        var (other, _) = await Registered();
        var createdResponse = await owner.Post(Path, Offer());
        var created = await owner.Json<JsonElement>(createdResponse, HttpStatusCode.Created);
        var id = created.GetProperty("id").GetInt64();
        Assert.Equal($"/api/listings/{id}", createdResponse.Headers.Location?.ToString());
        var detail = await (await api.Client.GetAsync($"/api/listings/{id}")).Content.ReadFromJsonAsync<JsonElement>();
        Assert.Equal("Anna z Krakowa", detail.GetProperty("authorName").GetString());
        Assert.Equal("manual", detail.GetProperty("source").GetString());
        Assert.Equal(JsonValueKind.Null, detail.GetProperty("sourceUrl").ValueKind);
        Assert.Equal(12000m, detail.GetProperty("pricePerM2Pln").GetDecimal());
        Assert.DoesNotContain(email, detail.GetRawText());
        Assert.False(detail.TryGetProperty("ownerUserId", out _));

        var results = await api.Client.GetFromJsonAsync<JsonElement>("/api/listings?city=Krak%C3%B3w&minArea=49&maxArea=51");
        Assert.Contains(results.GetProperty("items").EnumerateArray(), item =>
            item.GetProperty("id").GetInt64() == id && item.GetProperty("authorName").GetString() == "Anna z Krakowa");

        Assert.Empty(await other.Json<JsonElement[]>(await other.Get(Path)));
        Assert.Single(await owner.Json<JsonElement[]>(await owner.Get(Path)));
        Assert.Equal(HttpStatusCode.NotFound, (await other.Put($"{Path}/{id}", Offer("Someone else's edit"))).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await other.Delete($"{Path}/{id}")).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await owner.Delete($"{Path}/1")).StatusCode);

        Assert.Equal(HttpStatusCode.NoContent, (await owner.Put($"{Path}/{id}", Offer("Updated title"))).StatusCode);
        Assert.Equal(HttpStatusCode.NoContent, (await owner.Put($"{Path}/{id}", Offer("Updated title"))).StatusCode);
        Assert.Equal("Updated title", (await api.Client.GetFromJsonAsync<JsonElement>($"/api/listings/{id}")).GetProperty("title").GetString());
        Assert.Equal(HttpStatusCode.NoContent, (await other.Put($"/api/me/favorites/{id}")).StatusCode);
        Assert.Single(await other.Json<JsonElement[]>(await other.Get("/api/me/favorites")));
        Assert.Equal(HttpStatusCode.NoContent, (await owner.Delete($"{Path}/{id}")).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await api.Client.GetAsync($"/api/listings/{id}")).StatusCode);
        Assert.Empty(await owner.Json<JsonElement[]>(await owner.Get(Path)));
        Assert.Empty(await other.Json<JsonElement[]>(await other.Get("/api/me/favorites")));
    }

    [Fact]
    public async Task Publishing_requires_an_account_and_valid_fields()
    {
        var visitor = api.NewBrowser();
        Assert.Equal(HttpStatusCode.Unauthorized, (await visitor.Post(Path, Offer())).StatusCode);
        await visitor.Post("/api/session");
        Assert.Equal(HttpStatusCode.Forbidden, (await visitor.Post(Path, Offer())).StatusCode);
        var (owner, _) = await Registered();
        Assert.Equal(HttpStatusCode.BadRequest, (await owner.Post(Path, Offer("   "))).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await owner.Post(Path, Offer(areaM2: 0))).StatusCode);
    }

    private static object Offer(string title = "Jasne mieszkanie użytkownika", decimal areaM2 = 50m) =>
        new { title, authorName = "Anna z Krakowa", city = "Kraków", district = "Podgórze", description = "Blisko parku.", pricePln = 600000m, areaM2, rooms = 2, floor = 0, market = "secondary" };

    private async Task<(Browser Browser, string Email)> Registered()
    {
        var browser = api.NewBrowser();
        var email = $"manual-{Guid.NewGuid():N}@example.test";
        await browser.Json<Me>(await browser.Post("/api/session"));
        await browser.Json<Me>(await browser.Post("/api/auth/register", new Credentials(email, "correct horse")));
        return (browser, email);
    }
}

public sealed class ManualListingValidationTests
{
    [Fact]
    public void Decimal_validation_accepts_price_and_area_under_Polish_culture()
    {
        var originalCulture = CultureInfo.CurrentCulture;
        try
        {
            CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo("pl-PL");
            var input = new ManualListingInput
            {
                Title = "Mieszkanie",
                AuthorName = "Anna",
                City = "Kraków",
                PricePln = 600000.01m,
                AreaM2 = 50.50m,
            };
            Assert.True(Validator.TryValidateObject(input, new ValidationContext(input), [], validateAllProperties: true));
        }
        finally
        {
            CultureInfo.CurrentCulture = originalCulture;
        }
    }
}
