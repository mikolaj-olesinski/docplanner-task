"""Read-only client for the listings API. The chat never touches the database."""

import os

import httpx

BASE_URL = os.environ.get("LISTINGS_API_URL", "http://host.docker.internal:5080")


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
