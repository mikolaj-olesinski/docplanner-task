"""Read-only client for the listings API. The chat never touches the database."""

import os

import httpx

from identity import COOKIE

BASE_URL = os.environ.get("LISTINGS_API_URL", "http://host.docker.internal:5080")


def cookie(token: str) -> dict:
    return {"Cookie": f"{COOKIE}={token}"}


class ListingsApi:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(base_url=BASE_URL, timeout=15)

    async def search(self, params: dict) -> dict:
        response = await self.client.get("/api/listings", params=params)
        response.raise_for_status()
        return response.json()

    async def detail(self, listing_id: int) -> dict | None:
        response = await self.client.get(f"/api/listings/{int(listing_id)}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    async def filters(self) -> dict:
        response = await self.client.get("/api/listings/filters")
        response.raise_for_status()
        return response.json()

    # The calls below act for one visitor: their session token goes to the API as the session cookie.

    async def me(self, token: str) -> dict | None:
        """The user of the token, or None when the token is not a valid session."""
        response = await self.client.get("/api/me", headers=cookie(token))
        if response.status_code == 401:
            return None
        response.raise_for_status()
        return response.json()

    async def favorites(self, token: str) -> list[dict]:
        response = await self.client.get("/api/me/favorites", headers=cookie(token))
        response.raise_for_status()
        return response.json()

    async def recommendations(self, token: str) -> list[dict]:
        response = await self.client.get("/api/me/recommendations", headers=cookie(token))
        response.raise_for_status()
        return response.json()
