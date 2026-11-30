using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading.RateLimiting;
using Docplanner.Listings.Api.Accounts;
using Docplanner.Listings.Api.Data;
using Docplanner.Listings.Api.Listings;
using Docplanner.Listings.Api.Middleware;
using Microsoft.AspNetCore.HttpOverrides;
using MySqlConnector;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddHealthChecks();
builder.Services.AddExceptionHandler<BadRequestExceptionHandler>();
builder.Services.AddExceptionHandler<SessionRequiredExceptionHandler>();
builder.Services.AddExceptionHandler<TooManyAttemptsExceptionHandler>();
builder.Services.AddProblemDetails();
builder.Services.AddValidation();
builder.Services.AddOpenApi(options => options.AddOperationTransformer(ListingOpenApi.DescribeQuery));
builder.Services.ConfigureHttpJsonOptions(options =>
    options.SerializerOptions.Converters.Add(new JsonStringEnumConverter(JsonNamingPolicy.CamelCase)));

// The data source is created on first use, so /health answers even when MySQL is not configured or not up yet.
builder.Services.AddSingleton(provider =>
{
    var connectionString = provider.GetRequiredService<IConfiguration>().GetConnectionString("Listings")
        ?? throw new InvalidOperationException("Set ConnectionStrings__Listings to the MySQL connection string.");
    return new MySqlDataSourceBuilder(connectionString).Build();
});
builder.Services.AddMemoryCache();
builder.Services.AddHostedService<SessionCleanup>();

// Behind nginx every request comes from the proxy's address. The proxy sends the visitor's address in
// X-Forwarded-For, which the rate limits below need. The API port is published to localhost only (compose.yaml),
// so the header can only come from the proxy; if the API is ever exposed directly, list the proxy here instead.
builder.Services.Configure<ForwardedHeadersOptions>(options =>
{
    options.ForwardedHeaders = ForwardedHeaders.XForwardedFor | ForwardedHeaders.XForwardedProto;
    options.KnownIPNetworks.Clear();
    options.KnownProxies.Clear();
});

// Per-address limits on the calls that cost the most or create rows: password hashing and new guests.
// Values are per minute and can be changed in configuration (RateLimits:AuthPerMinute, RateLimits:SessionPerMinute).
builder.Services.AddRateLimiter(options =>
{
    options.RejectionStatusCode = StatusCodes.Status429TooManyRequests;
    options.AddPolicy(RateLimitPolicies.Auth, context => PerAddress(context, "RateLimits:AuthPerMinute", 10));
    options.AddPolicy(RateLimitPolicies.Session, context => PerAddress(context, "RateLimits:SessionPerMinute", 30));
    options.OnRejected = (context, _) =>
    {
        if (context.Lease.TryGetMetadata(MetadataName.RetryAfter, out var retryAfter))
        {
            context.HttpContext.Response.Headers.RetryAfter = ((int)Math.Ceiling(retryAfter.TotalSeconds)).ToString(System.Globalization.CultureInfo.InvariantCulture);
        }

        return ValueTask.CompletedTask;
    };
});

builder.Services.AddScoped<IListingService, ListingService>();
builder.Services.AddScoped<IAccountService, AccountService>();
builder.Services.AddScoped<FavoriteService>();
builder.Services.AddScoped<ManualListingService>();

var app = builder.Build();

app.UseForwardedHeaders();
app.UseExceptionHandler();
app.UseStatusCodePages();
app.UseRateLimiter();

app.UsePhotoFiles();

app.MapHealthChecks("/health");
app.MapOpenApi();
app.MapListings();
app.MapAccounts();
app.MapManualListings();

app.Run();

static RateLimitPartition<string> PerAddress(HttpContext context, string setting, int defaultPerMinute) =>
    RateLimitPartition.GetFixedWindowLimiter(
        context.Connection.RemoteIpAddress?.ToString() ?? "unknown",
        _ => new FixedWindowRateLimiterOptions
        {
            PermitLimit = context.RequestServices.GetRequiredService<IConfiguration>().GetValue(setting, defaultPerMinute),
            Window = TimeSpan.FromMinutes(1),
            QueueLimit = 0,
        });

/// <summary>Entry point marker so integration tests can host the API.</summary>
public partial class Program;
