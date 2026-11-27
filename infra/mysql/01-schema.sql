CREATE TABLE listings (
    source VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    external_id VARCHAR(100) COLLATE utf8mb4_0900_bin NOT NULL,
    title VARCHAR(255) NOT NULL,
    price_pln DECIMAL(12, 2) NULL,
    PRIMARY KEY (source, external_id)
) DEFAULT CHARACTER SET utf8mb4;

CREATE TABLE import_runs (
    id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    source VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    status ENUM('succeeded', 'failed') NOT NULL,
    attempts SMALLINT UNSIGNED NOT NULL,
    fetched INT UNSIGNED NOT NULL,
    saved INT UNSIGNED NOT NULL,
    rejected INT UNSIGNED NOT NULL,
    error_message VARCHAR(255) NULL,
    finished_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    INDEX import_runs_finished (finished_at)
) DEFAULT CHARACTER SET utf8mb4;
