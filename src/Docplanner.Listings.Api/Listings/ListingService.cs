using System.Text;
using System.Text.Json;
using Dapper;
using MySqlConnector;

namespace Docplanner.Listings.Api.Listings;

/// <summary>MySQL implementation of <see cref="IListingService"/>. Parameters are always bound, never concatenated.</summary>
public sealed class ListingService(MySqlDataSource dataSource) : IListingService
{
    static ListingService() => DefaultTypeMap.MatchNamesWithUnderscores = true;

    // Facts from the LLM worker. An offer that was not processed has no row, so its facts are unknown.
    private const string Join = "LEFT JOIN listing_enrichment e ON e.listing_id = l.id AND e.status = 'succeeded'";

    private const string AuthorJoin = "LEFT JOIN listing_authors a ON a.listing_id = l.id";

    private const string SummaryColumns = "l.id, l.title, l.city, l.district, l.price_pln, l.price_per_m2_pln, l.area_m2, l.rooms, l.floor, l.market, l.published_at, a.display_name AS author_name";

    // The map shows every match at once, so the response is capped to stay small.
    private const int MaxMapPoints = 1000;

    // A word between double quotes is a phrase. With the ngram parser every one of its
    // n-grams must follow the previous one, so "krak" matches "Kraków" but not "krakers".
    private const string Match = "MATCH(l.title, l.description) AGAINST (@search IN BOOLEAN MODE)";

    /// <inheritdoc />
    public async Task<ListingPage> SearchAsync(ListingQuery query, CancellationToken cancellationToken)
    {
        var terms = ListingQuery.SearchTerms(query.Q);
        var (where, parameters) = BuildWhere(query, terms);

        var sort = query.SortOrder() ?? (terms.Count > 0 ? ListingSort.Relevance : ListingSort.Newest);
        // The id is the last key so that pages never overlap or skip offers that tie.
        var orderBy = sort switch
        {
            ListingSort.Relevance => $"{Match} DESC, l.id DESC",
            ListingSort.PriceAsc => "l.price_pln IS NULL, l.price_pln, l.id DESC",
            ListingSort.PriceDesc => "l.price_pln IS NULL, l.price_pln DESC, l.id DESC",
            ListingSort.PricePerM2Asc => "l.price_per_m2_pln IS NULL, l.price_per_m2_pln, l.id DESC",
            ListingSort.AreaDesc => "l.area_m2 IS NULL, l.area_m2 DESC, l.id DESC",
            _ => "l.published_at IS NULL, l.published_at DESC, l.id DESC",
        };

        parameters.Add("limit", query.PageSize);
        parameters.Add("offset", (query.Page - 1) * query.PageSize);

        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var total = await connection.ExecuteScalarAsync<int>(
            new CommandDefinition($"SELECT COUNT(*) FROM listings l {Join} {where}", parameters, cancellationToken: cancellationToken));
        var rows = (await connection.QueryAsync<SummaryRow>(
            new CommandDefinition(
                $"SELECT {SummaryColumns} FROM listings l {Join} {AuthorJoin} {where} ORDER BY {orderBy} LIMIT @limit OFFSET @offset",
                parameters,
                cancellationToken: cancellationToken))).ToList();

        var mainPhotos = rows.Count == 0
            ? []
            : (await connection.QueryAsync<PhotoRow>(
                new CommandDefinition(
                    "SELECT listing_id, position, source_url, local_path FROM listing_photos WHERE position = 0 AND listing_id IN @ids",
                    new { ids = rows.Select(row => row.Id).ToArray() },
                    cancellationToken: cancellationToken))).ToDictionary(photo => photo.ListingId, photo => photo.ToPhoto());
        var items = rows.Select(row => row.ToSummary(mainPhotos.GetValueOrDefault(row.Id))).ToList();
        return new ListingPage(items, query.Page, query.PageSize, total, (total + query.PageSize - 1) / query.PageSize);
    }

    /// <summary>Builds the WHERE clause shared by the list and the map, so both show the same offers.</summary>
    private static (StringBuilder Where, DynamicParameters Parameters) BuildWhere(ListingQuery query, IReadOnlyList<string> terms)
    {
        var where = new StringBuilder("WHERE 1 = 1");
        var parameters = new DynamicParameters();

        if (terms.Count > 0)
        {
            parameters.Add("search", string.Join(' ', terms.Select(term => $"+\"{term}\"")));
            where.Append(" AND ").Append(Match);
        }

        AddFilter(where, parameters, "l.city = @city", "city", query.City);
        AddFilter(where, parameters, "l.district = @district", "district", query.District);
        AddFilter(where, parameters, "l.price_pln >= @minPrice", "minPrice", query.MinPrice);
        AddFilter(where, parameters, "l.price_pln <= @maxPrice", "maxPrice", query.MaxPrice);
        AddFilter(where, parameters, "l.area_m2 >= @minArea", "minArea", query.MinArea);
        AddFilter(where, parameters, "l.area_m2 <= @maxArea", "maxArea", query.MaxArea);
        AddFilter(where, parameters, "l.rooms >= @minRooms", "minRooms", query.MinRooms);
        AddFilter(where, parameters, "l.rooms <= @maxRooms", "maxRooms", query.MaxRooms);
        AddFilter(where, parameters, "e.balcony = @balcony", "balcony", query.Balcony);
        AddFilter(where, parameters, "e.parking = @parking", "parking", query.Parking);
        AddFilter(where, parameters, "e.elevator = @elevator", "elevator", query.Elevator);
        AddFilter(where, parameters, "e.monthly_fee_pln <= @maxFee", "maxFee", query.MaxFee);
        AddFilter(where, parameters, "l.market = @market", "market", query.MarketFilter()?.ToString().ToLowerInvariant());

        return (where, parameters);
    }

    /// <inheritdoc />
    public async Task<IReadOnlyList<MapPoint>> GetMapAsync(ListingQuery query, CancellationToken cancellationToken)
    {
        var (where, parameters) = BuildWhere(query, ListingQuery.SearchTerms(query.Q));
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var rows = await connection.QueryAsync<MapRow>(
            new CommandDefinition(
                $"SELECT l.id, l.title, l.latitude, l.longitude, l.price_pln, l.area_m2, l.rooms FROM listings l {Join} {where} AND l.latitude IS NOT NULL AND l.longitude IS NOT NULL ORDER BY l.id DESC LIMIT {MaxMapPoints}",
                parameters,
                cancellationToken: cancellationToken));
        return rows.Select(row => new MapPoint((long)row.Id, row.Title, row.Latitude, row.Longitude, row.PricePln, row.AreaM2, row.Rooms)).ToList();
    }

    /// <inheritdoc />
    public async Task<ListingDetail?> GetAsync(long id, CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var row = await connection.QuerySingleOrDefaultAsync<DetailRow>(
            new CommandDefinition(
                """
                SELECT l.id, l.title, l.description, l.city, l.district, l.latitude, l.longitude, l.price_pln, l.price_per_m2_pln,
                       l.area_m2, l.rooms, l.floor, l.market, l.advertiser_type, l.source, l.url, l.published_at,
                       l.first_seen_at, l.updated_at, a.display_name AS author_name
                FROM listings l LEFT JOIN listing_authors a ON a.listing_id = l.id WHERE l.id = @id
                """,
                new { id },
                cancellationToken: cancellationToken));
        if (row is null)
        {
            return null;
        }

        var photos = (await connection.QueryAsync<PhotoRow>(
            new CommandDefinition(
                "SELECT listing_id, position, source_url, local_path FROM listing_photos WHERE listing_id = @id ORDER BY position",
                new { id },
                cancellationToken: cancellationToken))).Select(photo => photo.ToPhoto()).ToList();
        var enrichment = await connection.QuerySingleOrDefaultAsync<EnrichmentRow>(
            new CommandDefinition(
                """
                SELECT description_md, balcony, parking, elevator, monthly_fee_pln, property_condition, highlights
                FROM listing_enrichment WHERE listing_id = @id AND status = 'succeeded'
                """,
                new { id },
                cancellationToken: cancellationToken));
        return row.ToDetail(photos, enrichment);
    }

    /// <inheritdoc />
    public async Task<IReadOnlyList<ListingSummary>> GetSummariesAsync(IReadOnlyCollection<long> ids, CancellationToken cancellationToken)
    {
        if (ids.Count == 0)
        {
            return [];
        }

        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var rows = (await connection.QueryAsync<SummaryRow>(
            new CommandDefinition($"SELECT {SummaryColumns} FROM listings l {AuthorJoin} WHERE l.id IN @ids", new { ids }, cancellationToken: cancellationToken))).ToDictionary(row => (long)row.Id);
        var photos = (await connection.QueryAsync<PhotoRow>(
            new CommandDefinition(
                "SELECT listing_id, position, source_url, local_path FROM listing_photos WHERE position = 0 AND listing_id IN @ids",
                new { ids },
                cancellationToken: cancellationToken))).ToDictionary(photo => photo.ListingId, photo => photo.ToPhoto());
        return ids.Where(rows.ContainsKey).Select(id => rows[id].ToSummary(photos.GetValueOrDefault((ulong)id))).ToList();
    }

    /// <inheritdoc />
    public async Task<IReadOnlyList<Accounts.Traits>> GetTraitsAsync(CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var rows = await connection.QueryAsync<TraitsRow>(
            new CommandDefinition(
                $"SELECT l.id, l.district, l.price_per_m2_pln, l.area_m2, l.rooms, e.balcony, e.parking, e.elevator FROM listings l {Join}",
                cancellationToken: cancellationToken));
        return rows.Select(row => new Accounts.Traits((long)row.Id, row.District, row.PricePerM2Pln, row.AreaM2, row.Rooms, row.Balcony, row.Parking, row.Elevator)).ToList();
    }

    /// <inheritdoc />
    public async Task<ListingFilters> GetFiltersAsync(CancellationToken cancellationToken)
    {
        await using var connection = await dataSource.OpenConnectionAsync(cancellationToken);
        var districts = (await connection.QueryAsync<DistrictOption>(
            new CommandDefinition(
                "SELECT DISTINCT city AS City, district AS District FROM listings WHERE city IS NOT NULL AND district IS NOT NULL ORDER BY city, district",
                cancellationToken: cancellationToken))).ToList();
        var cities = (await connection.QueryAsync<string>(
            new CommandDefinition(
                "SELECT DISTINCT city FROM listings WHERE city IS NOT NULL ORDER BY city",
                cancellationToken: cancellationToken))).ToList();
        var ranges = await connection.QuerySingleAsync<RangeRow>(
            new CommandDefinition(
                """
                SELECT MIN(price_pln) AS min_price, MAX(price_pln) AS max_price, MIN(area_m2) AS min_area, MAX(area_m2) AS max_area,
                       MIN(rooms) AS min_rooms, MAX(rooms) AS max_rooms
                FROM listings
                """,
                cancellationToken: cancellationToken));
        var hasAmenityFilters = await connection.ExecuteScalarAsync<bool>(
            new CommandDefinition(
                """
                SELECT EXISTS (
                    SELECT 1 FROM listing_enrichment
                    WHERE status = 'succeeded'
                      AND (balcony = TRUE OR parking = TRUE OR elevator = TRUE OR monthly_fee_pln IS NOT NULL)
                )
                """,
                cancellationToken: cancellationToken));
        return new ListingFilters(
            cities,
            districts,
            new Range<decimal>(ranges.MinPrice, ranges.MaxPrice),
            new Range<decimal>(ranges.MinArea, ranges.MaxArea),
            new Range<int>(ranges.MinRooms, ranges.MaxRooms),
            hasAmenityFilters);
    }

    private static void AddFilter(StringBuilder where, DynamicParameters parameters, string condition, string name, object? value)
    {
        if (value is null)
        {
            return;
        }

        where.Append(" AND ").Append(condition);
        parameters.Add(name, value);
    }

    private static DateTimeOffset? Utc(DateTime? value) =>
        value is null ? null : new DateTimeOffset(DateTime.SpecifyKind(value.Value, DateTimeKind.Utc));

    private sealed record SummaryRow(
        ulong Id, string Title, string? City, string? District, decimal? PricePln, decimal? PricePerM2Pln,
        decimal? AreaM2, byte? Rooms, byte? Floor, string? Market, DateTime? PublishedAt, string? AuthorName)
    {
        public ListingSummary ToSummary(Photo? mainPhoto) =>
            new((long)Id, Title, City, District, PricePln, PricePerM2Pln, AreaM2, Rooms, Floor, ParseEnum<Market>(Market), Utc(PublishedAt), mainPhoto, AuthorName);
    }

    private sealed record TraitsRow(ulong Id, string? District, decimal? PricePerM2Pln, decimal? AreaM2, byte? Rooms, bool? Balcony, bool? Parking, bool? Elevator);

    private sealed record MapRow(ulong Id, string Title, decimal Latitude, decimal Longitude, decimal? PricePln, decimal? AreaM2, byte? Rooms);

    private sealed record DetailRow(
        ulong Id, string Title, string? Description, string? City, string? District, decimal? Latitude, decimal? Longitude,
        decimal? PricePln, decimal? PricePerM2Pln, decimal? AreaM2, byte? Rooms, byte? Floor, string? Market,
        string? AdvertiserType, string Source, string? Url, DateTime? PublishedAt, DateTime FirstSeenAt, DateTime UpdatedAt, string? AuthorName)
    {
        public ListingDetail ToDetail(IReadOnlyList<Photo> photos, EnrichmentRow? enrichment) =>
            new((long)Id, Title, Description, City, District, Latitude, Longitude, PricePln, PricePerM2Pln, AreaM2, Rooms, Floor,
                ParseEnum<Market>(Market), ParseEnum<AdvertiserType>(AdvertiserType), Source, Url, Utc(PublishedAt),
                Utc(FirstSeenAt)!.Value, Utc(UpdatedAt)!.Value, photos.Count > 0 ? photos[0] : null, photos,
                enrichment?.DescriptionMd, enrichment?.ToFeatures(), AuthorName);
    }

    private sealed record EnrichmentRow(
        string? DescriptionMd, bool? Balcony, bool? Parking, bool? Elevator, decimal? MonthlyFeePln, string? PropertyCondition, string? Highlights)
    {
        public ListingFeatures ToFeatures() =>
            new(Balcony, Parking, Elevator, MonthlyFeePln, ParseEnum<PropertyCondition>(PropertyCondition?.Replace("_", string.Empty)), ParseHighlights(Highlights));

        private static IReadOnlyList<Highlight> ParseHighlights(string? json) =>
            json is null ? [] : JsonSerializer.Deserialize<List<Highlight>>(json, JsonSerializerOptions.Web) ?? [];
    }

    private sealed record PhotoRow(ulong ListingId, byte Position, string SourceUrl, string? LocalPath)
    {
        // A stored file is served by this API; otherwise the browser falls back to the portal CDN.
        public Photo ToPhoto() => new(LocalPath is null ? SourceUrl : PhotoFiles.RequestPath + "/" + LocalPath, SourceUrl);
    }

    private sealed record RangeRow(decimal? MinPrice, decimal? MaxPrice, decimal? MinArea, decimal? MaxArea, byte? MinRooms, byte? MaxRooms);

    private static T? ParseEnum<T>(string? value) where T : struct, Enum =>
        value is null ? null : Enum.Parse<T>(value, ignoreCase: true);
}
