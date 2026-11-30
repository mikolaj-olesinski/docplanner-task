using Microsoft.AspNetCore.Mvc.Testing;
using MySqlConnector;
using Testcontainers.MySql;

namespace Docplanner.Listings.Api.Tests;

/// <summary>
/// Starts a real MySQL with the production schema and hosts the API against it. The
/// full-text search depends on MySQL's ngram parser, so a fake database would prove nothing.
/// </summary>
public sealed class ApiFixture : IAsyncLifetime
{
    private readonly MySqlContainer _mysql = new MySqlBuilder("mysql:8.4").WithDatabase("listings")
        // Same flag as compose.yaml: with the default stopword list the ngram index drops every
        // two-letter token containing "a" or "i", which would make most Polish words unsearchable.
        .WithCommand("--innodb-ft-enable-stopword=OFF")
        .Build();
    private WebApplicationFactory<Program>? _factory;

    public string PhotoDirectory { get; } = Directory.CreateTempSubdirectory("photos").FullName;

    public HttpClient Client { get; private set; } = null!;

    public async ValueTask InitializeAsync()
    {
        await _mysql.StartAsync();
        await using (var connection = new MySqlConnection(_mysql.GetConnectionString()))
        {
            await connection.OpenAsync();
            // Use the same schema as Compose and apply the upgrade over existing synthetic offers.
            await new MySqlCommand(await File.ReadAllTextAsync("schema.sql") + SeedData.Sql + await File.ReadAllTextAsync("manual-listings.sql"), connection).ExecuteNonQueryAsync();
        }

        Directory.CreateDirectory(Path.Combine(PhotoDirectory, "otodom", "a1"));
        await File.WriteAllBytesAsync(Path.Combine(PhotoDirectory, "otodom", "a1", "0.jpg"), [1, 2, 3, 4]);

        _factory = new WebApplicationFactory<Program>().WithWebHostBuilder(builder =>
            builder.UseSetting("ConnectionStrings:Listings", _mysql.GetConnectionString()).UseSetting("Photos:Directory", PhotoDirectory));
        Client = _factory.CreateClient();
    }

    /// <summary>A client that keeps no cookies itself, so a test sees and controls the session cookie.</summary>
    public Browser NewBrowser() => new(_factory!.CreateClient(new WebApplicationFactoryClientOptions { HandleCookies = false }));

    public async ValueTask DisposeAsync()
    {
        Client.Dispose();
        if (_factory is not null)
        {
            await _factory.DisposeAsync();
        }

        await _mysql.DisposeAsync();
        Directory.Delete(PhotoDirectory, recursive: true);
    }
}
