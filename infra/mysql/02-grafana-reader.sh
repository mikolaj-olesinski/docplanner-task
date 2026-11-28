#!/bin/sh

# Use doubled quotes with NO_BACKSLASH_ESCAPES for a literal MySQL password.
reader_password=$(printf '%s' "$GRAFANA_DB_PASSWORD" | sed "s/'/''/g")

MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --user=root --database=listings <<SQL
SET SESSION sql_mode = 'NO_BACKSLASH_ESCAPES';
CREATE USER 'grafana_reader'@'%' IDENTIFIED BY '$reader_password';
GRANT SELECT ON listings.import_runs TO 'grafana_reader'@'%';
GRANT SELECT ON listings.listings TO 'grafana_reader'@'%';
GRANT SELECT ON listings.listing_photos TO 'grafana_reader'@'%';
GRANT SELECT ON listings.listing_enrichment TO 'grafana_reader'@'%';
GRANT SELECT ON listings.enrichment_runs TO 'grafana_reader'@'%';
SQL
