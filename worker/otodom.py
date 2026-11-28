"""Otodom adapter: flats for sale in Kraków.

The search page lists offer slugs. Each detail page embeds the full offer, including the
description and coordinates, in its __NEXT_DATA__ JSON.
"""

from listing import Listing, clean_text, decimal, floor, market, photo_urls, rooms, timestamp
from web import get, next_data

SEARCH_URL = "https://www.otodom.pl/pl/wyniki/sprzedaz/mieszkanie/malopolskie/krakow/krakow/krakow?page={page}"
OFFER_URL = "https://www.otodom.pl/pl/oferta/{slug}"
CROSS_LISTED_SOURCES = {"urn:site:olxpl": "olx"}


def search_slugs(pages):
    slugs = []
    for page in range(1, pages + 1):
        data = next_data(get(SEARCH_URL.format(page=page)))
        items = data["props"]["pageProps"]["data"]["searchAds"]["items"]
        # Developer projects ("INVESTMENT") group many units without one price or area.
        slugs.extend(
            item["slug"] for item in items if item.get("slug") and item.get("estate") == "FLAT"
        )
    return list(dict.fromkeys(slugs))


def fetch_offer(slug):
    return next_data(get(OFFER_URL.format(slug=slug)))["props"]["pageProps"]["ad"]


def location_name(ad, level):
    for location in ad.get("location", {}).get("reverseGeocoding", {}).get("locations", []):
        if location.get("locationLevel") == level:
            return location.get("name")
    return None


def parse_offer(ad):
    """Map one Otodom offer to a Listing, or return None if it lacks an identity."""
    external_id = str(ad.get("id") or "").strip()
    title = (ad.get("title") or "").strip()
    url = ad.get("url") or (OFFER_URL.format(slug=ad["slug"]) if ad.get("slug") else None)
    if not (external_id and title and url):
        return None

    characteristics = {item["key"]: item.get("value") for item in ad.get("characteristics", [])}
    coordinates = ad.get("location", {}).get("coordinates") or {}
    cross_source = CROSS_LISTED_SOURCES.get(ad.get("source"))
    return Listing(
        external_id=external_id,
        url=url,
        title=title,
        description=clean_text(ad.get("description")),
        city=location_name(ad, "city_or_village"),
        district=location_name(ad, "district"),
        latitude=decimal(coordinates.get("latitude"), "0.000001", 91),
        longitude=decimal(coordinates.get("longitude"), "0.000001", 181),
        price_pln=decimal(characteristics.get("price")),
        price_per_m2_pln=decimal(characteristics.get("price_per_m")),
        area_m2=decimal(characteristics.get("m"), upper=10_000),
        rooms=rooms(characteristics.get("rooms_num")),
        floor=floor(characteristics.get("floor_no")),
        market=market(ad.get("market") or characteristics.get("market")),
        advertiser_type=ad.get("advertiserType")
        if ad.get("advertiserType") in ("private", "business")
        else None,
        cross_listing_ref=f"{cross_source}:{ad['externalId']}"
        if cross_source and ad.get("externalId")
        else None,
        published_at=timestamp(ad.get("createdAt")),
        photo_urls=photo_urls(image.get("url") for image in ad.get("images") or []),
        source_fields={
            "characteristics": ad.get("characteristics", []),
            "features": ad.get("features", []),
            "source": ad.get("source"),
            "externalId": ad.get("externalId"),
        },
    )
