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

    public HttpClient Client { get; private set; } = null!;

    public async ValueTask InitializeAsync()
    {
        await _mysql.StartAsync();
        await using (var connection = new MySqlConnection(_mysql.GetConnectionString()))
        {
            await connection.OpenAsync();
            // The schema file is the one used by Compose; load it as-is, then add synthetic offers.
            await new MySqlCommand(await File.ReadAllTextAsync("schema.sql") + SeedData.Sql, connection).ExecuteNonQueryAsync();
        }

        _factory = new WebApplicationFactory<Program>().WithWebHostBuilder(builder =>
            builder.UseSetting("ConnectionStrings:Listings", _mysql.GetConnectionString()));
        Client = _factory.CreateClient();
    }

    public async ValueTask DisposeAsync()
    {
        Client.Dispose();
        if (_factory is not null)
        {
            await _factory.DisposeAsync();
        }

        await _mysql.DisposeAsync();
    }
}
