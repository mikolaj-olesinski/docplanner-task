"""HTTP front of the chat agent: POST /api/chat answers with a Server-Sent Events stream."""

import json
import logging
import os
import time
from collections import defaultdict, deque
from typing import Literal

from agent import build_graph, make_model, run_chat
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, Field

LOGGER = logging.getLogger(__name__)
MCP_URL = os.environ.get("MCP_URL", "http://listings-mcp:8000/mcp")
RATE_LIMIT = int(os.environ.get("CHAT_RATE_LIMIT", "20"))  # messages per client per minute
MAX_THREADS = 200  # conversations kept in memory; the oldest are dropped first


class ChatRequest(BaseModel):
    thread_id: str = Field(
        alias="threadId", min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$"
    )
    message: str = Field(min_length=1, max_length=1000)
    mode: Literal["advisor", "chat"] = "chat"


class Service:
    """Builds the graph on the first question, so the service starts even while the tool server is still starting."""

    def __init__(self, model=None, mcp_tools=None):
        self.model, self.mcp_tools, self.graph = model, mcp_tools, None
        self.saver = InMemorySaver()
        self.threads: deque[str] = deque()
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    async def get_graph(self):
        if self.graph is None:
            if self.mcp_tools is None:
                self.mcp_tools = await MultiServerMCPClient(
                    {"listings": {"url": MCP_URL, "transport": "streamable_http"}}
                ).get_tools()
            self.graph = build_graph(self.model or make_model(), self.mcp_tools, self.saver)
        return self.graph

    def limit(self, client: str) -> None:
        now, hits = time.monotonic(), self.hits[client]
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= RATE_LIMIT:
            raise HTTPException(429, "Za dużo wiadomości. Poczekaj chwilę.")
        hits.append(now)

    def remember(self, thread_id: str) -> None:
        if thread_id not in self.threads:
            self.threads.append(thread_id)
            while len(self.threads) > MAX_THREADS:
                self.saver.delete_thread(self.threads.popleft())


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def create_app(service: Service | None = None) -> FastAPI:
    service = service or Service()
    app = FastAPI(title="Listings chat", openapi_url=None, docs_url=None)

    @app.get("/health", response_class=PlainTextResponse)
    async def health() -> str:
        return "ok"

    @app.post("/api/chat")
    async def chat(body: ChatRequest, request: Request):
        service.limit(
            request.headers.get(
                "x-forwarded-for", request.client.host if request.client else "local"
            ).split(",")[0]
        )
        try:
            graph = await service.get_graph()
        except Exception:
            LOGGER.exception("chat tools are not available")
            raise HTTPException(503, "Asystent jest chwilowo niedostępny.") from None
        service.remember(body.thread_id)

        async def stream():
            async for event, data in run_chat(graph, body.thread_id, body.message, body.mode):
                yield sse(event, data)
            yield sse("done", {})

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app
