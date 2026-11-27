import json
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

SOURCES = ("sample-a", "sample-b")
FIXTURE_DIR = Path(__file__).parent / "fixtures"
PRICE = re.compile(r"(?:[0-9]{1,10}|[0-9]{1,3}(?: [0-9]{3}){1,3})(?:[.,][0-9]{1,2})?")


@dataclass
class SourceBatch:
    fetched: int
    rejected: int
    listings: list[tuple[str, str, Decimal | None]]


def price_pln(value):
    if value is None:
        return None
    text = str(value).replace("\u00a0", " ").strip().removesuffix("zł").strip()
    if not PRICE.fullmatch(text):
        return None
    price = Decimal(text.replace(" ", "").replace(",", "."))
    return price.quantize(Decimal("0.01")) if 0 < price < 10_000_000_000 else None


def read_source(source):
    if source not in SOURCES:
        raise KeyError(source)
    records = json.loads((FIXTURE_DIR / f"{source}.json").read_text(encoding="utf-8"))
    listings = []
    for record in records:
        external_id = record.get("id", "").strip()
        title = record.get("title", "").strip()
        if external_id and title:
            listings.append((external_id, title, price_pln(record.get("price"))))
    return SourceBatch(len(records), len(records) - len(listings), listings)
