using Dapper;
using MySqlConnector;

namespace Docplanner.Listings.Api.Listings;

internal sealed class ManualListingService(MySqlDataSource dataSource)
{
    public async Task<IReadOnlyList<OwnListing>> ListAsync(long userId, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var rows = await connection.QueryAsync<OwnListingRow>(new CommandDefinition(
            """
            SELECT l.id, l.title FROM listing_authors a JOIN listings l ON l.id = a.listing_id
            WHERE a.user_id = @userId ORDER BY l.id DESC
            """, new { userId }, cancellationToken: cancellationToken));
        return rows.Select(row => new OwnListing((long)row.Id, row.Title)).ToList();
    }

    public async Task<long> CreateAsync(long userId, ManualListingInput input, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        await using var transaction = await connection.BeginTransactionAsync(cancellationToken);
        var id = await connection.ExecuteScalarAsync<long>(new CommandDefinition(
            """
            INSERT INTO listings (source, external_id, title, description, city, district, price_pln, price_per_m2_pln,
                                  area_m2, rooms, floor, market, published_at, source_fields)
            VALUES ('manual', UUID(), @title, @description, @city, @district, @pricePln, @pricePerM2Pln,
                    @areaM2, @rooms, @floor, @market, UTC_TIMESTAMP(), JSON_OBJECT());
            SELECT LAST_INSERT_ID();
            """, Parameters(userId, input), transaction, cancellationToken: cancellationToken));
        await connection.ExecuteAsync(new CommandDefinition(
            "INSERT INTO listing_authors (listing_id, user_id, display_name) VALUES (@id, @userId, @name)",
            new { id, userId, name = input.AuthorName.Trim() }, transaction, cancellationToken: cancellationToken));
        await transaction.CommitAsync(cancellationToken);
        return id;
    }

    public async Task<bool> UpdateAsync(long userId, long id, ManualListingInput input, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var count = await connection.ExecuteAsync(new CommandDefinition(
            """
            UPDATE listings l JOIN listing_authors a ON a.listing_id = l.id
            SET l.title = @title, l.description = @description, l.city = @city, l.district = @district,
                l.price_pln = @pricePln, l.price_per_m2_pln = @pricePerM2Pln, l.area_m2 = @areaM2,
                l.rooms = @rooms, l.floor = @floor, l.market = @market, a.display_name = @authorName,
                l.updated_at = CURRENT_TIMESTAMP(3)
            WHERE l.id = @id AND a.user_id = @userId
            """, Parameters(userId, input, id), cancellationToken: cancellationToken));
        return count > 0;
    }

    public async Task<bool> DeleteAsync(long userId, long id, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var count = await connection.ExecuteAsync(new CommandDefinition(
            """
            DELETE FROM listings WHERE id = @id AND EXISTS (
                SELECT 1 FROM listing_authors WHERE listing_id = @id AND user_id = @userId
            )
            """, new { id, userId }, cancellationToken: cancellationToken));
        return count > 0;
    }

    private static object Parameters(long userId, ManualListingInput input, long id = 0)
    {
        var pricePln = decimal.Round(input.PricePln, 2, MidpointRounding.AwayFromZero);
        var areaM2 = decimal.Round(input.AreaM2, 2, MidpointRounding.AwayFromZero);
        return new
        {
            id,
            userId,
            title = input.Title.Trim(),
            authorName = input.AuthorName.Trim(),
            city = input.City.Trim(),
            district = string.IsNullOrWhiteSpace(input.District) ? null : input.District.Trim(),
            description = string.IsNullOrWhiteSpace(input.Description) ? null : input.Description.Trim(),
            pricePln,
            pricePerM2Pln = decimal.Round(pricePln / areaM2, 2, MidpointRounding.AwayFromZero),
            areaM2,
            input.Rooms,
            input.Floor,
            market = input.Market?.ToString().ToLowerInvariant(),
        };
    }

    private sealed record OwnListingRow(ulong Id, string Title);
}
