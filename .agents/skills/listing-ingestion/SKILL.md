---
name: listing-ingestion
description: Use when evaluating a real estate marketplace source, building or changing a listing importer, or checking the quality of normalized marketplace data and repeat imports.
---

# Listing ingestion

## Evaluate a source

1. Read the publisher's access and reuse terms. Prefer a documented feed, API, or public listing pages. Use a bounded probe and confirm any fields you intend to republish.
2. Compare several detail pages with their extracted records. Include an incomplete offer and confirm what date, price, area, and status mean. Record listing IDs, source URLs, and observation time. Keep contact details and unrelated personal information out of fixtures.
3. To sample roughly 100 offers, define the eligible listing pool, sample unique IDs with a recorded seed, and report how many candidates were eligible, fetched, and successfully normalized. Evidence from a small probe applies to the URLs inspected.

## Normalize and persist

- Preserve the source and stable external ID as the import identity. Keep a link that opens the original offer. Preserve query parameters that carry that identity.
- Parse localized numbers explicitly. For example, `1 245 000,50 zł` is PLN 1,245,000.50, and `42,5 m²` is 42.5 m². Distinguish total price from price per square meter and label auction starting prices. Store absent or ambiguous optional values as null.
- Preserve useful description text and remove markup and boilerplate. Use small synthetic fixtures to reproduce parser edge cases. Record any source-specific assumptions.
- Import the same sample twice and check that row counts stay stable. Check that a fresh observation can update an existing offer. Treat potential duplicates across different source IDs as candidates for review.

## Report evidence

Report counts fetched, accepted, rejected, and repeated by source. Include missing-value counts for city, price, and area, common rejection reasons, and the outcome of the repeat-import check.
