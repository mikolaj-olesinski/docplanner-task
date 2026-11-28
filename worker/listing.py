"""The normalized listing record shared by every source adapter."""

import html
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

TAG = re.compile(r"<[^>]+>")
LINE_BREAK = re.compile(r"<br\s*/?>|</li>|</ul>|</ol>|</div>", re.IGNORECASE)
PARAGRAPH_END = re.compile(r"</p>", re.IGNORECASE)
BLANK_LINES = re.compile(r"\n\s*\n+")
SPACES = re.compile(r"[ \t ]+")
MAX_PHOTOS = 10
# Both portals serve photos from OLX Group's CDN, which resizes on request with ";s=WxH".
PHOTO_SIZE = ";s=1280x1024"
CDN_SIZE = re.compile(r";s=\d+x\d+$")
ROOM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}


@dataclass
class Listing:
    """One offer as stored in MySQL. Unknown optional values stay None."""

    external_id: str
    url: str
    title: str
    description: str | None = None
    city: str | None = None
    district: str | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    price_pln: Decimal | None = None
    price_per_m2_pln: Decimal | None = None
    area_m2: Decimal | None = None
    rooms: int | None = None
    floor: int | None = None
    market: str | None = None
    advertiser_type: str | None = None
    cross_listing_ref: str | None = None
    published_at: datetime | None = None
    # Photo URLs on the portal's CDN, in the portal's order. The first one is the main photo.
    photo_urls: list[str] = field(default_factory=list)
    source_fields: dict = field(default_factory=dict)


@dataclass
class SourceBatch:
    fetched: int
    rejected: int
    listings: list[Listing]


def decimal(value, places="0.01", upper=Decimal("10000000000")):
    """Parse a number the source already gave in machine form, such as 569000 or "44.47"."""
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value).replace(",", ".").strip())
    except InvalidOperation:
        return None
    if not number.is_finite():
        return None
    return number.quantize(Decimal(places)) if 0 < number < upper else None


def clean_text(value):
    """Turn listing HTML into plain paragraphs. Returns None for empty text."""
    if not value:
        return None
    text = html.unescape(TAG.sub("", LINE_BREAK.sub("\n", PARAGRAPH_END.sub("\n\n", value))))
    lines = [SPACES.sub(" ", line).strip() for line in text.splitlines()]
    text = BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()
    return text or None


def rooms(value):
    """Map "2", "two", or "TWO" to 2. Open-ended values such as "more" become None."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if text.isdigit():
        return int(text) or None
    return ROOM_WORDS.get(text)


def floor(value):
    """Map "floor_3" to 3 and the ground floor to 0. Basements and "10+" become None."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("ground_floor", "floor_0", "parter"):
        return 0
    match = re.fullmatch(r"floor_(\d{1,2})", text)
    return int(match.group(1)) if match else None


def market(value):
    text = str(value or "").strip().lower()
    return text if text in ("primary", "secondary") else None


def timestamp(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    # MySQL DATETIME has no zone, so store UTC.
    return parsed.astimezone(UTC).replace(tzinfo=None) if parsed.tzinfo else parsed


def photo_urls(urls):
    """Request one consistent size from the CDN, drop duplicates, and keep the first MAX_PHOTOS."""
    result = []
    for url in urls:
        if isinstance(url, str) and url.startswith("https://"):
            sized = CDN_SIZE.sub("", url) + PHOTO_SIZE
            if sized not in result:
                result.append(sized)
    return result[:MAX_PHOTOS]
