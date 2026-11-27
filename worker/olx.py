"""OLX adapter: flats for sale in Kraków.

Each search page embeds about 50 complete offers, including the description, in its
__PRERENDERED_STATE__ JSON, so no detail pages are needed.
"""

from listing import Listing, clean_text, decimal, floor, market, photo_urls, rooms, timestamp
from web import get, prerendered_state

SEARCH_URL = "https://www.olx.pl/nieruchomosci/mieszkania/sprzedaz/krakow/?page={page}"


def search_offers(pages):
    offers = {}
    for page in range(1, pages + 1):
        state = prerendered_state(get(SEARCH_URL.format(page=page)))
        for ad in state["listing"]["listing"]["ads"]:
            offers.setdefault(ad.get("id"), ad)
    return list(offers.values())


def parse_offer(ad):
    """Map one OLX offer to a Listing, or return None if it lacks an identity."""
    external_id = str(ad.get("id") or "").strip()
    title = (ad.get("title") or "").strip()
    url = ad.get("url")
    if not (external_id and title and url):
        return None

    params = {param["key"]: param.get("normalizedValue") for param in ad.get("params", [])}
    location = ad.get("location") or {}
    coordinates = ad.get("map") or {}
    price = ((ad.get("price") or {}).get("regularPrice") or {})
    return Listing(
        external_id=external_id,
        url=url,
        title=title,
        description=clean_text(ad.get("description")),
        city=location.get("cityName"),
        district=location.get("districtName"),
        # OLX shows an approximate pin unless the seller chose an exact one.
        latitude=decimal(coordinates.get("lat"), "0.000001", 91),
        longitude=decimal(coordinates.get("lon"), "0.000001", 181),
        price_pln=decimal(price.get("value")) if price.get("currencyCode") == "PLN" else None,
        price_per_m2_pln=decimal(params.get("price_per_m")),
        area_m2=decimal(params.get("m"), upper=10_000),
        rooms=rooms(params.get("rooms")),
        floor=floor(params.get("floor_select")),
        market=market(params.get("market")),
        advertiser_type="business" if ad.get("isBusiness") else "private",
        published_at=timestamp(ad.get("createdTime")),
        photo_urls=photo_urls(ad.get("photos") or []),
        source_fields={
            "params": ad.get("params", []),
            "location": location,
            "approximateLocation": not coordinates.get("show_detailed", False),
        },
    )
