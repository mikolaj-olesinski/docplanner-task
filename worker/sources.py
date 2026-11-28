"""Source registry: which adapter reads each source and how the sample is drawn."""

import json
import random
from dataclasses import dataclass
from pathlib import Path

import olx
import otodom
from listing import SourceBatch
from web import SourceUnavailable

FIXTURE_DIR = Path(__file__).parent / "fixtures"
SAMPLE_SEED = 20261127


@dataclass(frozen=True)
class Source:
    name: str
    queue: str
    search_pages: int
    sample_size: int


SOURCES = {
    "otodom": Source("otodom", "listings.import.otodom", search_pages=3, sample_size=50),
    "olx": Source("olx", "listings.import.olx", search_pages=2, sample_size=50),
}


def sample(items, size, seed=SAMPLE_SEED):
    """Draw a repeatable random sample from the candidate pool."""
    items = list(items)
    return items if len(items) <= size else random.Random(seed).sample(items, size)


def read_live(source):
    if source.name == "otodom":
        slugs = sample(otodom.search_slugs(source.search_pages), source.sample_size)
        records = []
        for slug in slugs:
            try:
                records.append(otodom.fetch_offer(slug))
            except SourceUnavailable:
                # A withdrawn or throttled detail page costs one offer, not the whole run.
                records.append(None)
        return records, otodom.parse_offer
    offers = sample(olx.search_offers(source.search_pages), source.sample_size)
    return offers, olx.parse_offer


def read_fixture(source):
    """Synthetic offers in the source's own JSON shape, for tests and offline demos."""
    records = json.loads((FIXTURE_DIR / f"{source.name}.json").read_text(encoding="utf-8"))
    return records, otodom.parse_offer if source.name == "otodom" else olx.parse_offer


def read_source(name, offline=False):
    source = SOURCES[name]
    records, parse = read_fixture(source) if offline else read_live(source)
    listings = [
        listing
        for listing in (parse(record) for record in records if record is not None)
        if listing is not None
    ]
    return SourceBatch(len(records), len(records) - len(listings), listings)
