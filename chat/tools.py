"""The listing tools behind the MCP server.

Every number the chat shows comes from here, not from the model: sums, medians, comparisons and
the similarity score are computed in code from API data. A missing fact is None ("the description
does not say"), never False.
"""

import asyncio
import statistics

import httpx
from api import ListingsApi

FILTERS = {
    "q": "q",
    "city": "city",
    "district": "district",
    "market": "market",
    "min_price": "minPrice",
    "max_price": "maxPrice",
    "min_area": "minArea",
    "max_area": "maxArea",
    "min_rooms": "minRooms",
    "max_rooms": "maxRooms",
    "balcony": "balcony",
    "parking": "parking",
    "elevator": "elevator",
    "max_fee": "maxFee",
    "sort": "sort",
}
MAX_SHOWN = 10
MANY_RESULTS = 15
STATS_PAGES = 5


def api_params(filters: dict) -> dict:
    """Keep only known, non-empty filters, under the API's own parameter names."""
    out = {}
    for key, value in filters.items():
        if key in FILTERS and value is not None and value != "":
            out[FILTERS[key]] = str(value).lower() if isinstance(value, bool) else value
    return out


def brief(item: dict, detail: dict | None = None) -> dict:
    out = {
        "id": item["id"],
        "title": item.get("title"),
        "district": item.get("district"),
        "price_pln": item.get("pricePln"),
        "area_m2": item.get("areaM2"),
        "rooms": item.get("rooms"),
        "floor": item.get("floor"),
        "price_per_m2_pln": item.get("pricePerM2Pln"),
        "market": item.get("market"),
        "url": f"/oferty/{item['id']}",
    }
    features = (detail or item).get("features")
    if features:
        out["features"] = {
            k: features.get(k)
            for k in ("balcony", "parking", "elevator", "monthlyFeePln", "condition")
        }
    return out


async def guarded(call):
    """Turn an API refusal into data the model can read and correct, instead of an exception."""
    try:
        return await call
    except httpx.HTTPStatusError as e:
        problem = (
            e.response.json()
            if e.response.headers.get("content-type", "").startswith("application/")
            else {}
        )
        return {
            "error": problem.get("detail")
            or problem.get("title")
            or f"API answered {e.response.status_code}"
        }
    except httpx.TransportError:
        return {"error": "The listings API is not reachable right now."}


async def search_listings(api: ListingsApi, limit: int = 8, **filters) -> dict:
    async def run():
        page = await api.search(
            {**api_params(filters), "pageSize": max(1, min(int(limit), MAX_SHOWN))}
        )
        details = await asyncio.gather(*(api.detail(i["id"]) for i in page["items"]))
        total = page["totalItems"]
        result = {
            "total": total,
            "shown": len(page["items"]),
            "listings": [brief(i, d) for i, d in zip(page["items"], details, strict=True)],
        }
        if total == 0:
            result["hint"] = (
                "No offers in the database match. Say so; do not invent offers. Offer to relax one filter."
            )
        elif total > MANY_RESULTS:
            result["hint"] = (
                "Many matches: ask the user ONE short question that narrows them (budget, rooms, district)."
            )
        return result

    return await guarded(run())


async def get_listing(api: ListingsApi, listing_id: int) -> dict:
    async def run():
        detail = await api.detail(listing_id)
        if detail is None:
            return {"error": f"There is no offer with id {listing_id}."}
        features = detail.get("features") or {}
        return {
            **brief(detail, detail),
            "source": detail.get("source"),
            "source_url": detail.get("sourceUrl"),
            "highlights": features.get("highlights", []),
            "enriched": bool(features),
        }

    return await guarded(run())


async def get_listing_text(api: ListingsApi, listing_id: int, max_chars: int = 3000) -> dict:
    async def run():
        detail = await api.detail(listing_id)
        if detail is None:
            return {"error": f"There is no offer with id {listing_id}."}
        text = detail.get("description") or ""
        return {
            "id": listing_id,
            "title": detail.get("title"),
            "description": text[:max_chars],
            "truncated": len(text) > max_chars,
        }

    return await guarded(run())


def _rows(listings: list[dict]) -> list[dict]:
    fields = [
        ("Cena (PLN)", "price_pln"),
        ("Cena za m² (PLN)", "price_per_m2_pln"),
        ("Powierzchnia (m²)", "area_m2"),
        ("Pokoje", "rooms"),
        ("Piętro", "floor"),
        ("Dzielnica", "district"),
    ]
    rows = [
        {"field": label, "values": {str(x["id"]): x[key] for x in listings}}
        for label, key in fields
    ]
    for label, key in [
        ("Balkon", "balcony"),
        ("Parking", "parking"),
        ("Winda", "elevator"),
        ("Czynsz (PLN)", "monthlyFeePln"),
        ("Stan", "condition"),
    ]:
        rows.append(
            {
                "field": label,
                "values": {str(x["id"]): (x.get("features") or {}).get(key) for x in listings},
            }
        )
    return rows


def _best(listings: list[dict], key: str, pick=min) -> int | None:
    known = [x for x in listings if x.get(key) is not None]
    return pick(known, key=lambda x: x[key])["id"] if known else None


async def compare_listings(api: ListingsApi, ids: list[int]) -> dict:
    ids = list(dict.fromkeys(int(i) for i in ids))
    if not 2 <= len(ids) <= 4:
        return {"error": "Give 2 to 4 distinct offer ids."}

    async def run():
        details = await asyncio.gather(*(api.detail(i) for i in ids))
        missing = [i for i, d in zip(ids, details, strict=True) if d is None]
        if missing:
            return {"error": f"No offer with id {missing}."}
        listings = [brief(d, d) for d in details]
        return {
            "listings": listings,
            "rows": _rows(listings),
            "best": {
                "lowest_price": _best(listings, "price_pln"),
                "lowest_price_per_m2": _best(listings, "price_per_m2_pln"),
                "largest_area": _best(listings, "area_m2", max),
            },
            "note": "A null value means the offer does not state it.",
        }

    return await guarded(run())


def similarity(ref: dict, other: dict) -> tuple[float, list[str]]:
    """Score 0..10 between two offers, with the reasons in Polish. Nothing is guessed: a missing value scores 0."""
    score, why = 0.0, []

    def closeness(a, b, tolerance):
        return 0.0 if a is None or b is None else max(0.0, 1 - abs(a - b) / (tolerance * max(a, b)))

    if ref.get("district") and ref["district"] == other.get("district"):
        score += 3
        why.append(f"ta sama dzielnica ({ref['district']})")
    part = closeness(ref.get("pricePerM2Pln"), other.get("pricePerM2Pln"), 0.3)
    score += 2 * part
    if part > 0.6:
        why.append("podobna cena za m²")
    part = closeness(ref.get("areaM2"), other.get("areaM2"), 0.4)
    score += 2 * part
    if part > 0.6:
        why.append("podobny metraż")
    if ref.get("rooms") is not None and other.get("rooms") is not None:
        gap = abs(ref["rooms"] - other["rooms"])
        score += {0: 2, 1: 1}.get(gap, 0)
        if gap == 0:
            why.append(f"tyle samo pokoi ({ref['rooms']})")
    a, b = ref.get("features") or {}, other.get("features") or {}
    shared = [
        name
        for key, name in (("balcony", "balkon"), ("parking", "parking"), ("elevator", "winda"))
        if a.get(key) is True and b.get(key) is True
    ]
    score += min(len(shared), 3)
    if shared:
        why.append("oba mają: " + ", ".join(shared))
    return round(score, 1), why


async def find_similar(api: ListingsApi, listing_id: int, limit: int = 5) -> dict:
    async def run():
        ref = await api.detail(listing_id)
        if ref is None:
            return {"error": f"There is no offer with id {listing_id}."}
        params = {"pageSize": 100, "sort": "newest"}
        if ref.get("city"):
            params["city"] = ref["city"]
        if ref.get("pricePln"):
            params.update(minPrice=int(ref["pricePln"] * 0.6), maxPrice=int(ref["pricePln"] * 1.4))
        page = await api.search(params)
        candidates = [i for i in page["items"] if i["id"] != ref["id"]]
        scored = sorted(((similarity(ref, i), i) for i in candidates), key=lambda p: -p[0][0])[
            : max(1, min(int(limit), MAX_SHOWN))
        ]
        details = await asyncio.gather(*(api.detail(i["id"]) for _, i in scored))
        return {
            "reference": brief(ref, ref),
            "similar": [
                {**brief(i, d), "score": s, "why": why}
                for ((s, why), i), d in zip(scored, details, strict=True)
            ],
            "note": "Score 0-10 computed from district, price per m², area, rooms and shared features.",
        }

    return await guarded(run())


def _median(values):
    values = [v for v in values if v is not None]
    return round(statistics.median(values)) if values else None


def _summary(items: list[dict]) -> dict:
    prices = [i["pricePln"] for i in items if i.get("pricePln") is not None]
    return {
        "count": len(items),
        "median_price_pln": _median(prices),
        "median_price_per_m2_pln": _median(i.get("pricePerM2Pln") for i in items),
        "min_price_pln": min(prices, default=None),
        "max_price_pln": max(prices, default=None),
    }


async def price_stats(api: ListingsApi, **filters) -> dict:
    """Count, median price and price per m² for the offers matching the filters, plus a split by district."""

    async def run():
        items, page_number, total = [], 1, 0
        while page_number <= STATS_PAGES:
            page = await api.search({**api_params(filters), "pageSize": 100, "page": page_number})
            items += page["items"]
            total = page.get("totalItems", len(items))
            if page_number >= page["totalPages"]:
                break
            page_number += 1
        result = _summary(items)
        # Say so when the page cap cut the sample, so the numbers are not presented as complete.
        result["matching_offers"] = max(total, len(items))
        result["partial"] = len(items) < result["matching_offers"]
        if not filters.get("district"):
            groups: dict[str, list[dict]] = {}
            for i in items:
                groups.setdefault(i.get("district") or "brak dzielnicy", []).append(i)
            result["by_district"] = sorted(
                ({"district": d, **_summary(g)} for d, g in groups.items()),
                key=lambda g: -g["count"],
            )[:10]
        return result

    return await guarded(run())


async def get_filters(api: ListingsApi) -> dict:
    return await guarded(api.filters())


MAX_FAVORITES_SHOWN = 20


async def my_favorites(api: ListingsApi, token: str | None) -> dict:
    """The offers the signed-in visitor saved, with the same facts as get_listing."""
    if not token:
        return {"error": "The user is not identified, so there are no favorites to read."}

    async def run():
        items = (await api.favorites(token))[:MAX_FAVORITES_SHOWN]
        details = await asyncio.gather(*(api.detail(i["id"]) for i in items))
        listings = [brief(i, d) for i, d in zip(items, details, strict=True)]
        result = {"total": len(listings), "listings": listings}
        if not listings:
            result["hint"] = (
                "The user has not saved any offers yet. Say so and suggest saving some with the heart button."
            )
        return result

    return await guarded(run())


async def recommend_for_me(api: ListingsApi, token: str | None) -> dict:
    """Offers similar to the user's favorites, scored by the API, each with the reasons."""
    if not token:
        return {"error": "The user is not identified, so there are no recommendations."}

    async def run():
        recommended = await api.recommendations(token)
        if not recommended:
            return {
                "total": 0,
                "hint": "No recommendations: the user has no favorites yet. Ask them to save a few offers.",
            }
        details = await asyncio.gather(*(api.detail(r["listing"]["id"]) for r in recommended))
        return {
            "total": len(recommended),
            "recommended": [
                {
                    **brief(r["listing"], d),
                    "score": r["score"],
                    "similar_to_favorite": r["similarTo"],
                    "why": r["reasons"],
                }
                for r, d in zip(recommended, details, strict=True)
            ],
            "note": "Score 0-12 from district, price per m², area, rooms and shared features, against the closest favorite.",
        }

    return await guarded(run())
