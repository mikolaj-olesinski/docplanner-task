namespace Docplanner.Listings.Api.Tests;

/// <summary>Synthetic offers. Ids are fixed so the tests can name them.</summary>
internal static class SeedData
{
    // 1 Kraków Krowodrza, 2 Kraków Podgórze (no price), 3 Kraków Nowa Huta (no published date),
    // 4 Warszawa Mokotów, 5 Kraków Krowodrza (primary market), 6 Kraków Stare Miasto.
    public const string Sql = """

        INSERT INTO import_runs (id, source, status, attempts, fetched, saved, rejected)
        VALUES ('00000000-0000-0000-0000-000000000001', 'otodom', 'succeeded', 1, 6, 6, 0);

        INSERT INTO listings
            (id, source, external_id, url, title, description, city, district, latitude, longitude, price_pln, price_per_m2_pln,
             area_m2, rooms, floor, market, advertiser_type, published_at, source_fields, last_run_id)
        VALUES
            (1, 'otodom', 'a1', 'https://example.test/a1', 'Jasne mieszkanie z balkonem', 'Spokojna okolica, blisko parku.', 'Kraków', 'Krowodrza', 50.07, 19.92, 600000, 12000, 50, 2, 3, 'secondary', 'private', '2026-11-20 08:00:00', '{}', '00000000-0000-0000-0000-000000000001'),
            (2, 'olx', 'a2', 'https://example.test/a2', 'Mieszkanie do remontu', 'Duży balkon, trzeci pokój jako gabinet.', 'Kraków', 'Podgórze', 50.04, 19.95, NULL, NULL, 72.5, 3, 1, 'secondary', 'business', '2026-11-21 08:00:00', '{}', '00000000-0000-0000-0000-000000000001'),
            (3, 'olx', 'a3', 'https://example.test/a3', 'Kawalerka przy metrze', NULL, 'Kraków', 'Nowa Huta', 50.07, 20.03, 350000, 10000, 35, 1, 0, 'secondary', 'private', NULL, '{}', '00000000-0000-0000-0000-000000000001'),
            (4, 'otodom', 'a4', 'https://example.test/a4', 'Apartament z widokiem', 'Wysoki standard, garaż.', 'Warszawa', 'Mokotów', 52.19, 21.0, 1200000, 15000, 80, 4, 7, 'primary', 'business', '2026-11-19 08:00:00', '{}', '00000000-0000-0000-0000-000000000001'),
            (5, 'otodom', 'a5', 'https://example.test/a5', 'Nowe mieszkanie od dewelopera', 'Balkon i komórka lokatorska.', 'Kraków', 'Krowodrza', 50.08, 19.91, 700000, 14000, 50, 2, 2, 'primary', 'business', '2026-11-22 08:00:00', '{}', '00000000-0000-0000-0000-000000000001'),
            (6, 'otodom', 'a6', 'https://example.test/a6', 'Mieszkanie w kamienicy', 'Centrum, balkon od podwórka.', 'Kraków', 'Stare Miasto', 50.06, 19.94, 900000, 18000, 50, 2, 2, 'secondary', 'private', '2026-11-18 08:00:00', '{}', '00000000-0000-0000-0000-000000000001');

        -- Offer 1: two photos, the main one stored locally. Offer 2: one photo that failed to download.
        INSERT INTO listing_photos (listing_id, position, source_url, local_path, size_bytes) VALUES
            (1, 0, 'https://cdn.example.test/a1-0.jpg', 'otodom/a1/0.jpg', 4),
            (1, 1, 'https://cdn.example.test/a1-1.jpg', NULL, NULL),
            (2, 0, 'https://cdn.example.test/a2-0.jpg', NULL, NULL);

        -- Offer 1: processed, balcony and a fee, no parking. Offer 5: processed, everything present, wording check failed (no Markdown).
        -- Offer 6: the model call failed, so its facts are unknown.
        INSERT INTO listing_enrichment
            (listing_id, source_hash, status, model, description_md, balcony, parking, elevator, monthly_fee_pln, property_condition, highlights)
        VALUES
            (1, 'h1', 'succeeded', 'test', '**Spokojna** okolica, blisko parku.', 1, 0, NULL, 650, 'good', '[{"label": "Balkon", "value": "tak"}]'),
            (5, 'h5', 'succeeded', 'test', NULL, 1, 1, 1, 400, 'new', '[]'),
            (6, 'h6', 'failed', 'test', NULL, NULL, NULL, NULL, NULL, NULL, NULL);
        """;
}
