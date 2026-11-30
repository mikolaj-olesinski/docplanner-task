using System.Text.Json;
using System.Text.Json.Serialization;
using Docplanner.Listings.Api.Accounts;
using Docplanner.Listings.Api.Listings;
using Docplanner.Listings.Api.Middleware;
using MySqlConnector;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddHealthChecks();
builder.Services.AddExceptionHandler<BadRequestExceptionHandler>();
builder.Services.AddExceptionHandler<SessionRequiredExceptionHandler>();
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
builder.Services.AddScoped<IListingService, ListingService>();
builder.Services.AddScoped<IAccountService, AccountService>();
builder.Services.AddScoped<FavoriteService>();
builder.Services.AddScoped<ManualListingService>();

var app = builder.Build();

app.UseExceptionHandler();
app.UseStatusCodePages();

app.UsePhotoFiles();

app.MapHealthChecks("/health");
app.MapOpenApi();
app.MapListings();
app.MapAccounts();
app.MapManualListings();

app.Run();

/// <summary>Entry point marker so integration tests can host the API.</summary>
public partial class Program;
