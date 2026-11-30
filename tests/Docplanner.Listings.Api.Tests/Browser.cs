using System.Net;
using System.Net.Http.Json;

namespace Docplanner.Listings.Api.Tests;

/// <summary>A browser stand-in: keeps the session cookie by hand so tests can replay an old one.</summary>
public sealed class Browser(HttpClient client)
{
    public string? Cookie { get; set; }

    public string? SetCookieHeader { get; private set; }

    public Task<HttpResponseMessage> Get(string url) => Send(HttpMethod.Get, url);

    public Task<HttpResponseMessage> Put(string url, object? body = null) => Send(HttpMethod.Put, url, body);

    public Task<HttpResponseMessage> Delete(string url) => Send(HttpMethod.Delete, url);

    public Task<HttpResponseMessage> Post(string url, object? body = null, string? forwardedFor = null) => Send(HttpMethod.Post, url, body, forwardedFor);

    public async Task<T> Json<T>(HttpResponseMessage response, HttpStatusCode expected = HttpStatusCode.OK)
    {
        Assert.Equal(expected, response.StatusCode);
        return (await response.Content.ReadFromJsonAsync<T>(Api.Json))!;
    }

    private async Task<HttpResponseMessage> Send(HttpMethod method, string url, object? body = null, string? forwardedFor = null)
    {
        using var request = new HttpRequestMessage(method, url);
        if (Cookie is not null)
        {
            request.Headers.Add("Cookie", Cookie);
        }

        if (forwardedFor is not null)
        {
            request.Headers.Add("X-Forwarded-For", forwardedFor);
        }

        if (body is not null)
        {
            request.Content = JsonContent.Create(body);
        }

        var response = await client.SendAsync(request);
        if (response.Headers.TryGetValues("Set-Cookie", out var values))
        {
            SetCookieHeader = values.First(value => value.StartsWith("listings_session=", StringComparison.Ordinal));
            var pair = SetCookieHeader.Split(';')[0];
            Cookie = pair == "listings_session=" || SetCookieHeader.Contains("expires=Thu, 01 Jan 1970", StringComparison.OrdinalIgnoreCase) ? null : pair;
        }

        return response;
    }
}

internal static class Api
{
    public static readonly System.Text.Json.JsonSerializerOptions Json = new(System.Text.Json.JsonSerializerDefaults.Web)
    {
        Converters = { new System.Text.Json.Serialization.JsonStringEnumConverter(System.Text.Json.JsonNamingPolicy.CamelCase) },
    };
}
