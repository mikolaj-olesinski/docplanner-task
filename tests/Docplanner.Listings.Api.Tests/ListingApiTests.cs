using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using System.Text.Json.Serialization;
using Docplanner.Listings.Api.Listings;

namespace Docplanner.Listings.Api.Tests;

public sealed class ListingApiTests(ApiFixture api) : IClassFixture<ApiFixture>
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web) { Converters = { new JsonStringEnumConverter(JsonNamingPolicy.CamelCase) } };

    private async Task<long[]> Ids(string query)
    {
        var page = await Get(query);
        return page.Items.Select(item => item.Id).ToArray();
    }

    private async Task<long[]> Sorted(string query) => (await Ids(query)).Order().ToArray();

    private async Task<ListingPage> Get(string query)
    {
        var response = await api.Client.GetAsync($"/api/listings{query}");
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        return (await response.Content.ReadFromJsonAsync<ListingPage>(Json))!;
    }

    [Fact]
    public async Task Without_parameters_lists_newest_first_and_offers_without_a_date_last()
    {
        var page = await Get("");

        Assert.Equal(new long[] { 5L, 2, 1, 4, 6, 3 }, page.Items.Select(item => item.Id));
        Assert.Equal(6, page.TotalItems);
        Assert.Equal(1, page.TotalPages);
        Assert.Null(page.Items.Single(item => item.Id == 5).MainPhoto);
        Assert.Equal(new Photo("/api/photos/otodom/a1/0.jpg", "https://cdn.example.test/a1-0.jpg"), page.Items.Single(item => item.Id == 1).MainPhoto);
        Assert.Equal(new Photo("https://cdn.example.test/a2-0.jpg", "https://cdn.example.test/a2-0.jpg"), page.Items.Single(item => item.Id == 2).MainPhoto);
    }

    [Fact]
    public async Task Paging_returns_disjoint_pages_and_the_total()
    {
        var first = await Get("?pageSize=4&page=1");
        var second = await Get("?pageSize=4&page=2");
        var beyond = await Get("?pageSize=4&page=3");

        Assert.Equal(4, first.Items.Count);
        Assert.Equal(2, second.Items.Count);
        Assert.Empty(first.Items.Select(i => i.Id).Intersect(second.Items.Select(i => i.Id)));
        Assert.Equal((6, 2), (first.TotalItems, first.TotalPages));
        Assert.Empty(beyond.Items);
        Assert.Equal(6, beyond.TotalItems);
    }

    [Fact]
    public async Task Text_search_ignores_case_and_accents_and_requires_every_word()
    {
        Assert.Equal(new long[] { 1L, 2, 5, 6 }, await Sorted("?q=BALKON"));
        Assert.Equal(new long[] { 5L }, await Ids("?q=balkon+komorka"));
        Assert.Equal(new long[] { 4L }, await Ids("?q=garaz"));
        Assert.Empty(await Ids("?q=basen"));
    }

    [Fact]
    public async Task Text_search_matches_a_word_stem_and_defaults_to_relevance_order()
    {
        Assert.Equal(new long[] { 1L, 2, 5, 6 }, await Sorted("?q=mieszkani"));
        Assert.Equal(await Ids("?q=balkon&sort=relevance"), await Ids("?q=balkon"));
    }

    [Fact]
    public async Task Filters_combine()
    {
        Assert.Equal(new long[] { 1L, 5 }, await Sorted("?city=krakow&district=Krowodrza"));
        Assert.Equal(new long[] { 5L, 4 }, await Ids("?market=primary"));
        Assert.Equal(new long[] { 1L, 5, 6, 4 }, await Ids("?minArea=50&minPrice=500000&sort=priceAsc"));
        Assert.Equal(new long[] { 1L, 5, 6 }, await Ids("?minRooms=2&maxRooms=2&maxPrice=900000&sort=priceAsc"));
        Assert.Equal(new long[] { 2L }, await Ids("?minArea=70&maxArea=75"));
    }

    [Fact]
    public async Task Feature_filters_use_only_facts_the_model_extracted()
    {
        Assert.Equal(new long[] { 1L, 5 }, await Sorted("?balcony=true"));
        Assert.Equal(new long[] { 5L }, await Ids("?parking=true"));
        Assert.Equal(new long[] { 5L }, await Ids("?elevator=true"));
        Assert.Equal(new long[] { 5L }, await Ids("?maxFee=500"));
        Assert.Equal(new long[] { 5L }, await Ids("?balcony=true&maxFee=500&q=balkon"));
        Assert.Equal(new long[] { 1L }, await Ids("?parking=false"));
    }

    [Fact]
    public async Task Detail_carries_markdown_and_features_only_for_processed_offers()
    {
        using var processed = JsonDocument.Parse(await api.Client.GetStringAsync("/api/listings/1"));
        var root = processed.RootElement;
        Assert.Equal("**Spokojna** okolica, blisko parku.", root.GetProperty("descriptionMarkdown").GetString());
        var features = root.GetProperty("features");
        Assert.True(features.GetProperty("balcony").GetBoolean());
        Assert.False(features.GetProperty("parking").GetBoolean());
        Assert.Equal(JsonValueKind.Null, features.GetProperty("elevator").ValueKind);
        Assert.Equal(650m, features.GetProperty("monthlyFeePln").GetDecimal());
        Assert.Equal("good", features.GetProperty("condition").GetString());
        Assert.Equal("Balkon", features.GetProperty("highlights")[0].GetProperty("label").GetString());

        using var failed = JsonDocument.Parse(await api.Client.GetStringAsync("/api/listings/6"));
        Assert.Equal(JsonValueKind.Null, failed.RootElement.GetProperty("features").ValueKind);
        Assert.Equal(JsonValueKind.Null, failed.RootElement.GetProperty("descriptionMarkdown").ValueKind);
    }

    [Fact]
    public async Task Offers_without_a_value_sort_last_and_ties_are_ordered_by_id()
    {
        Assert.Equal(new long[] { 3L, 1, 5, 6, 4, 2 }, await Ids("?sort=priceAsc"));
        Assert.Equal(new long[] { 4L, 6, 5, 1, 3, 2 }, await Ids("?sort=priceDesc"));
        Assert.Equal(new long[] { 3L, 1, 5, 4, 6, 2 }, await Ids("?sort=pricePerM2Asc"));
        Assert.Equal(new long[] { 4L, 2, 6, 5, 1, 3 }, await Ids("?sort=areaDesc"));
    }

    [Fact]
    public async Task Detail_returns_the_full_offer_with_stable_field_names()
    {
        var response = await api.Client.GetAsync("/api/listings/1");
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        using var body = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        var root = body.RootElement;

        Assert.Equal("Jasne mieszkanie z balkonem", root.GetProperty("title").GetString());
        Assert.Equal("Spokojna okolica, blisko parku.", root.GetProperty("description").GetString());
        Assert.Equal(600000m, root.GetProperty("pricePln").GetDecimal());
        Assert.Equal("secondary", root.GetProperty("market").GetString());
        Assert.Equal("private", root.GetProperty("advertiserType").GetString());
        Assert.Equal("otodom", root.GetProperty("source").GetString());
        Assert.Equal("https://example.test/a1", root.GetProperty("sourceUrl").GetString());
        Assert.Equal(DateTimeOffset.Parse("2026-11-20T08:00:00Z"), root.GetProperty("publishedAt").GetDateTimeOffset());
        Assert.Equal("/api/photos/otodom/a1/0.jpg", root.GetProperty("mainPhoto").GetProperty("url").GetString());
        var photos = root.GetProperty("photos").EnumerateArray().ToArray();
        Assert.Equal(2, photos.Length);
        Assert.Equal("https://cdn.example.test/a1-1.jpg", photos[1].GetProperty("url").GetString());
        Assert.Equal("https://cdn.example.test/a1-1.jpg", photos[1].GetProperty("sourceUrl").GetString());
    }

    [Fact]
    public async Task Offer_without_photos_has_null_main_photo_and_no_photos()
    {
        var root = (await api.Client.GetFromJsonAsync<JsonElement>("/api/listings/5", Json));
        Assert.Equal(JsonValueKind.Null, root.GetProperty("mainPhoto").ValueKind);
        Assert.Equal(0, root.GetProperty("photos").GetArrayLength());
    }

    [Fact]
    public async Task Stored_photo_files_are_served_and_other_paths_are_not()
    {
        var photo = await api.Client.GetAsync("/api/photos/otodom/a1/0.jpg");
        Assert.Equal(HttpStatusCode.OK, photo.StatusCode);
        Assert.Equal("image/jpeg", photo.Content.Headers.ContentType?.MediaType);
        Assert.Equal(new byte[] { 1, 2, 3, 4 }, await photo.Content.ReadAsByteArrayAsync());
        Assert.Equal(HttpStatusCode.NotFound, (await api.Client.GetAsync("/api/photos/otodom/a1/9.jpg")).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await api.Client.GetAsync("/api/photos/../../etc/passwd")).StatusCode);
    }

    [Fact]
    public async Task Unknown_offer_returns_problem_details()
    {
        var response = await api.Client.GetAsync("/api/listings/999");

        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.Equal("application/problem+json", response.Content.Headers.ContentType?.MediaType);
    }

    [Theory]
    [InlineData("?minPrice=5&maxPrice=1")]
    [InlineData("?pageSize=101")]
    [InlineData("?page=0")]
    [InlineData("?sort=cheapest")]
    [InlineData("?market=garage")]
    [InlineData("?q=a")]
    [InlineData("?sort=relevance")]
    [InlineData("?minRooms=abc")]
    public async Task Invalid_parameters_return_400_problem_details(string query)
    {
        var response = await api.Client.GetAsync($"/api/listings{query}");

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Equal("application/problem+json", response.Content.Headers.ContentType?.MediaType);
    }

    [Fact]
    public async Task Search_text_is_never_interpreted_as_query_syntax()
    {
        var response = await api.Client.GetAsync("/api/listings?q=" + Uri.EscapeDataString("\"; DROP TABLE listings; -- +-*<>()~@balkon"));

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(6, (await Get("")).TotalItems);
    }

    [Fact]
    public async Task Map_returns_every_matching_offer_with_coordinates_and_ignores_paging()
    {
        var all = (await api.Client.GetFromJsonAsync<MapPoint[]>("/api/listings/map?pageSize=1&page=2", Json))!;
        var krowodrza = await api.Client.GetFromJsonAsync<MapPoint[]>("/api/listings/map?district=Krowodrza&balcony=true", Json);

        Assert.Equal(new long[] { 1L, 2, 3, 4, 5, 6 }, all.Select(point => point.Id).Order());
        Assert.Equal(new MapPoint(1, "Jasne mieszkanie z balkonem", 50.07m, 19.92m, 600000, 50, 2), all.Single(point => point.Id == 1));
        Assert.Equal(new long[] { 1L, 5 }, krowodrza!.Select(point => point.Id).Order());
    }

    [Fact]
    public async Task Map_rejects_invalid_filters_like_the_list()
    {
        var response = await api.Client.GetAsync("/api/listings/map?minPrice=900&maxPrice=100");

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Filters_endpoint_lists_cities_districts_and_ranges()
    {
        var filters = await api.Client.GetFromJsonAsync<ListingFilters>("/api/listings/filters", Json);

        Assert.Equal(["Kraków", "Warszawa"], filters!.Cities);
        Assert.Contains(new DistrictOption("Kraków", "Nowa Huta"), filters.Districts);
        Assert.Equal((350000m, 1200000m), (filters.PricePln.Min, filters.PricePln.Max));
        Assert.Equal((35m, 80m), (filters.AreaM2.Min, filters.AreaM2.Max));
        Assert.Equal((1, 4), (filters.Rooms.Min, filters.Rooms.Max));
    }

    [Fact]
    public async Task Filters_endpoint_reports_availability_of_amenity_data()
    {
        using var body = JsonDocument.Parse(await api.Client.GetStringAsync("/api/listings/filters"));

        Assert.True(body.RootElement.TryGetProperty("hasAmenityFilters", out var available));
        Assert.True(available.GetBoolean());
    }

    [Fact]
    public async Task Published_openapi_document_matches_docs_openapi_json()
    {
        var served = await api.Client.GetStringAsync("/openapi/v1.json");
        var path = Path.Combine(AppContext.BaseDirectory, "../../../../../docs/openapi.json");
        var formatted = JsonSerializer.Serialize(JsonDocument.Parse(served).RootElement, new JsonSerializerOptions { WriteIndented = true }) + "\n";

        if (Environment.GetEnvironmentVariable("UPDATE_OPENAPI") == "1")
        {
            await File.WriteAllTextAsync(path, formatted);
        }

        Assert.True(File.Exists(path), "docs/openapi.json is missing. Run with UPDATE_OPENAPI=1.");
        Assert.True(
            formatted == await File.ReadAllTextAsync(path),
            "The API contract changed. Review the change, then regenerate docs/openapi.json with UPDATE_OPENAPI=1.");
    }
}
