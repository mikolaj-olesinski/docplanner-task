"""MCP server with the listing tools. The chat agent connects to it; so can any other MCP client.

It reads only through the listings API and exposes no write operation. Two tools act for the signed-in visitor; who that is
comes from a request header (see identity.py), never from a tool argument.
"""

import os
from typing import Annotated

import tools
from api import ListingsApi
from identity import HEADER
from mcp.server.fastmcp import Context, FastMCP
from pydantic import Field
from starlette.requests import Request
from starlette.responses import PlainTextResponse

mcp = FastMCP("listings", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
_api: ListingsApi | None = None


def api() -> ListingsApi:
    global _api
    _api = _api or ListingsApi()
    return _api


def token_of(ctx: Context) -> str | None:
    """The visitor's session token, sent by the chat service as a header. It is not a tool argument, so the model never sees it."""
    request = ctx.request_context.request
    return request.headers.get(HEADER) if request is not None else None


Id = Annotated[int, Field(description="Offer id")]


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


@mcp.tool()
async def search_listings(
    q: str | None = None,
    city: str | None = None,
    district: str | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    min_area: float | None = None,
    max_area: float | None = None,
    min_rooms: int | None = None,
    max_rooms: int | None = None,
    balcony: bool | None = None,
    parking: bool | None = None,
    elevator: bool | None = None,
    max_fee: int | None = None,
    market: str | None = None,
    sort: str | None = None,
    limit: int = 8,
) -> dict:
    """Search offers in the database. Prices are PLN, area m². `balcony`, `parking`, `elevator`: true keeps offers that state
    it, false keeps offers that say it is absent; offers whose text is silent are excluded either way. `market` is primary or
    secondary. `sort` is relevance, newest, priceAsc, priceDesc, pricePerM2Asc or areaDesc. `q` is a free-text word search.
    Returns the total number of matches and up to `limit` offers with their facts."""
    return await tools.search_listings(
        api(),
        limit=limit,
        q=q,
        city=city,
        district=district,
        min_price=min_price,
        max_price=max_price,
        min_area=min_area,
        max_area=max_area,
        min_rooms=min_rooms,
        max_rooms=max_rooms,
        balcony=balcony,
        parking=parking,
        elevator=elevator,
        max_fee=max_fee,
        market=market,
        sort=sort,
    )


@mcp.tool()
async def get_listing(listing_id: Id) -> dict:
    """One offer with its extracted facts (balcony, parking, elevator, monthly fee, condition) and key features."""
    return await tools.get_listing(api(), listing_id)


@mcp.tool()
async def get_listing_text(listing_id: Id) -> dict:
    """The original advertiser text of one offer. Use it when a question is about a detail the extracted facts do not cover."""
    return await tools.get_listing_text(api(), listing_id)


@mcp.tool()
async def compare_listings(
    listing_ids: Annotated[list[int], Field(description="2 to 4 offer ids")],
) -> dict:
    """Compare 2 to 4 offers side by side: a table of facts and which one has the lowest price, price per m² and largest area."""
    return await tools.compare_listings(api(), listing_ids)


@mcp.tool()
async def find_similar(listing_id: Id, limit: int = 5) -> dict:
    """Offers most similar to the given one (district, price per m², area, rooms, shared features), each with the reasons."""
    return await tools.find_similar(api(), listing_id, limit)


@mcp.tool()
async def price_stats(
    city: str | None = None,
    district: str | None = None,
    min_rooms: int | None = None,
    max_rooms: int | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    balcony: bool | None = None,
    parking: bool | None = None,
    elevator: bool | None = None,
) -> dict:
    """Count, median price and median price per m² of the matching offers, split by district. Use it for questions about the market. If `partial` is true, the numbers cover only the first part of the matches (say so)."""
    return await tools.price_stats(
        api(),
        city=city,
        district=district,
        min_rooms=min_rooms,
        max_rooms=max_rooms,
        min_price=min_price,
        max_price=max_price,
        balcony=balcony,
        parking=parking,
        elevator=elevator,
    )


@mcp.tool()
async def get_filters() -> dict:
    """Cities, districts and the price, area and room ranges that exist in the database. Use the exact district names."""
    return await tools.get_filters(api())


@mcp.tool()
async def get_my_favorites(ctx: Context) -> dict:
    """The offers the current user saved as favorites, with their facts. Use it when the user mentions their favorites,
    what they liked or saved, or asks you to take it into account."""
    return await tools.my_favorites(api(), token_of(ctx))


@mcp.tool()
async def recommend_for_me(ctx: Context) -> dict:
    """Offers similar to the current user's favorites (not including the favorites), each with a score and the reasons.
    Use it when the user asks what you would recommend for them, or for something like what they saved."""
    return await tools.recommend_for_me(api(), token_of(ctx))


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
