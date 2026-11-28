-- Accent- and case-insensitive collation: a search for "krakow" matches "Kraków".
ALTER DATABASE listings CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE TABLE import_runs (
    id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    source VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    status ENUM('succeeded', 'failed') NOT NULL,
    attempts SMALLINT UNSIGNED NOT NULL,
    fetched INT UNSIGNED NOT NULL,
    saved INT UNSIGNED NOT NULL,
    rejected INT UNSIGNED NOT NULL,
    -- Photos stored in the local photo volume by this run, including ones already on disk.
    photos_saved INT UNSIGNED NOT NULL DEFAULT 0,
    error_message VARCHAR(255) NULL,
    -- Celery node that ran the last attempt, e.g. celery@worker-otodom.
    worker VARCHAR(255) NULL,
    -- Start of the last attempt. Retry delays are not included in the duration.
    started_at TIMESTAMP(3) NULL,
    finished_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    INDEX import_runs_finished (finished_at)
);

CREATE TABLE listings (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    -- Import identity: the same offer imported again updates this row.
    source VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    external_id VARCHAR(100) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    url VARCHAR(500) NOT NULL,
    title VARCHAR(255) NOT NULL,
    description TEXT NULL,
    city VARCHAR(100) NULL,
    district VARCHAR(100) NULL,
    latitude DECIMAL(9, 6) NULL,
    longitude DECIMAL(9, 6) NULL,
    price_pln DECIMAL(12, 2) NULL,
    price_per_m2_pln DECIMAL(10, 2) NULL,
    area_m2 DECIMAL(7, 2) NULL,
    rooms TINYINT UNSIGNED NULL,
    floor TINYINT UNSIGNED NULL,
    market ENUM('primary', 'secondary') NULL,
    advertiser_type ENUM('private', 'business') NULL,
    -- Set when the source says the offer was copied from another portal, e.g. "olx:1115289984".
    cross_listing_ref VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
    published_at DATETIME NULL,
    -- Selected raw fields kept for audit and later re-parsing. Contact details are not stored.
    source_fields JSON NOT NULL,
    last_run_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    first_seen_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    updated_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),

    UNIQUE KEY listings_source_external (source, external_id),
    -- Equality on city first, then a range on area or price (e.g. Kraków, 40-80 m²).
    KEY listings_city_area (city, area_m2),
    KEY listings_city_price (city, price_pln),
    KEY listings_cross_listing (cross_listing_ref),
    -- ngram tokenizes Polish words without a stemmer.
    FULLTEXT KEY listings_text (title, description) WITH PARSER ngram
);

-- One row per photo, in the portal's order; position 0 is the main photo.
-- Files live in the local photo volume, never in Git. local_path is NULL when the
-- download failed or the import ran offline, so the CDN URL remains the fallback.
CREATE TABLE listing_photos (
    listing_id BIGINT UNSIGNED NOT NULL,
    position TINYINT UNSIGNED NOT NULL,
    source_url VARCHAR(1000) NOT NULL,
    local_path VARCHAR(255) NULL,
    size_bytes INT UNSIGNED NULL,
    PRIMARY KEY (listing_id, position),
    CONSTRAINT listing_photos_listing FOREIGN KEY (listing_id) REFERENCES listings (id) ON DELETE CASCADE
);

-- Facts and tidy text that the LLM worker extracts from a description. One row per listing.
-- A missing fact is NULL, never false: "no balcony mentioned" is not "no balcony".
-- source_hash is the SHA-256 of the title and description that were sent, so an unchanged offer is not sent again.
CREATE TABLE listing_enrichment (
    listing_id BIGINT UNSIGNED NOT NULL PRIMARY KEY,
    source_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    status ENUM('succeeded', 'failed') NOT NULL,
    model VARCHAR(100) NULL,
    -- The description formatted as Markdown by the program from the model's line numbers, so no word changes.
    description_md MEDIUMTEXT NULL,
    balcony BOOLEAN NULL,
    parking BOOLEAN NULL,
    elevator BOOLEAN NULL,
    monthly_fee_pln DECIMAL(10, 2) NULL,
    property_condition ENUM('to_renovate', 'good', 'renovated', 'new') NULL,
    -- [{"label": "Balkon", "value": "tak, południowy"}, ...] for the "key features" table.
    highlights JSON NULL,
    error_message VARCHAR(255) NULL,
    prompt_tokens INT UNSIGNED NOT NULL DEFAULT 0,
    completion_tokens INT UNSIGNED NOT NULL DEFAULT 0,
    enriched_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    KEY listing_enrichment_balcony (balcony),
    KEY listing_enrichment_parking (parking),
    KEY listing_enrichment_elevator (elevator),
    CONSTRAINT listing_enrichment_listing FOREIGN KEY (listing_id) REFERENCES listings (id) ON DELETE CASCADE
);

-- One row per enrichment task, for the dashboards.
CREATE TABLE enrichment_runs (
    id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    selected INT UNSIGNED NOT NULL,
    succeeded INT UNSIGNED NOT NULL,
    failed INT UNSIGNED NOT NULL,
    prompt_tokens INT UNSIGNED NOT NULL,
    completion_tokens INT UNSIGNED NOT NULL,
    model VARCHAR(100) NULL,
    started_at TIMESTAMP(3) NOT NULL,
    finished_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    INDEX enrichment_runs_finished (finished_at)
);

-- Visitors. Everyone starts as a guest (no e-mail); registering fills in email and password_hash on the same row,
-- so what the guest saved stays. password_hash is "pbkdf2-sha256$iterations$salt$hash".
CREATE TABLE users (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    email VARCHAR(254) NULL,
    password_hash VARCHAR(255) NULL,
    created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    UNIQUE KEY users_email (email)
);

-- Browser sessions. The cookie holds a random token; only its SHA-256 is stored, so a leaked database cannot be replayed.
CREATE TABLE sessions (
    token_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    user_id BIGINT UNSIGNED NOT NULL,
    expires_at TIMESTAMP(3) NOT NULL,
    KEY sessions_user (user_id),
    KEY sessions_expires (expires_at),
    CONSTRAINT sessions_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

-- Offers a user saved.
CREATE TABLE favorites (
    user_id BIGINT UNSIGNED NOT NULL,
    listing_id BIGINT UNSIGNED NOT NULL,
    created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    PRIMARY KEY (user_id, listing_id),
    CONSTRAINT favorites_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT favorites_listing FOREIGN KEY (listing_id) REFERENCES listings (id) ON DELETE CASCADE
);
