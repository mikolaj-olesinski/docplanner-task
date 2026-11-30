-- A listing published here has no portal URL or import run.
ALTER TABLE listings
    MODIFY url VARCHAR(500) NULL,
    MODIFY last_run_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NULL;

CREATE TABLE IF NOT EXISTS listing_authors (
    listing_id BIGINT UNSIGNED NOT NULL PRIMARY KEY,
    user_id BIGINT UNSIGNED NOT NULL,
    display_name VARCHAR(60) NOT NULL,
    INDEX listing_authors_user (user_id, listing_id),
    CONSTRAINT listing_authors_listing FOREIGN KEY (listing_id) REFERENCES listings (id) ON DELETE CASCADE,
    CONSTRAINT listing_authors_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT
);
