namespace Docplanner.Listings.Api.Accounts;

/// <summary>The session cookie. It holds a random token; only its SHA-256 is stored in the database.</summary>
internal static class SessionCookie
{
    public const string Name = "listings_session";
    public static readonly TimeSpan Lifetime = TimeSpan.FromDays(90);

    public static string? Read(HttpContext context) => context.Request.Cookies[Name];

    public static void Write(HttpContext context, string token) =>
        context.Response.Cookies.Append(Name, token, new CookieOptions
        {
            HttpOnly = true, // not readable by scripts
            SameSite = SameSiteMode.Lax, // not sent on cross-site POST/PUT/DELETE, which is the CSRF defence
            Secure = context.Request.IsHttps,
            Path = "/",
            MaxAge = Lifetime,
            IsEssential = true,
        });

    public static void Clear(HttpContext context) => context.Response.Cookies.Delete(Name, new CookieOptions { Path = "/" });
}
