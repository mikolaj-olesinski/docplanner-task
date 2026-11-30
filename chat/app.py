"""HTTP front of the chat agent.

POST /api/chat answers with a Server-Sent Events stream. Every endpoint needs a session: the visitor's cookie is checked
against the listings API, conversations are stored per user, and the rate limit counts per user.
"""

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Literal

import aiomysql
import httpx
from agent import build_graph, history, make_model, run_chat
from api import ListingsApi
from fastapi import Depends, FastAPI, HTTPException, Path, Request
from fastapi.responses import PlainTextResponse, Response, StreamingResponse
from identity import COOKIE, ContextAuth, session_token
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.mysql.aio import AIOMySQLSaver
from pydantic import BaseModel, Field
from store import EXPIRE_BATCH, ThreadStore
from tools import brief

LOGGER = logging.getLogger(__name__)
MCP_URL = os.environ.get("MCP_URL", "http://listings-mcp:8000/mcp")
# The database shared by every chat instance: LangGraph checkpoints, the conversation list and the rate limit counters.
DB_URL = os.environ.get("CHAT_DB_URL", "mysql://chat:chat@mysql:3306/chat")
EXPIRE_AFTER_DAYS = int(
    os.environ.get("CHAT_EXPIRE_DAYS", "30")
)  # idle conversations are deleted after this long
RATE_LIMIT = int(os.environ.get("CHAT_RATE_LIMIT", "20"))  # messages per user per minute
# Answers streaming at the same moment in this process. One turn can call the model up to MAX_STEPS times, so
# without a cap a burst of visitors could queue far more paid calls than the model provider allows.
MAX_CONCURRENT_TURNS = int(os.environ.get("CHAT_MAX_CONCURRENT_TURNS", "8"))
MAX_ATTACHED = 5  # offers per question; more would swamp the prompt
THREAD_ID = {"min_length": 8, "max_length": 64, "pattern": r"^[A-Za-z0-9-]+$"}
ThreadId = Annotated[str, Path(**THREAD_ID)]


class ChatRequest(BaseModel):
    thread_id: str = Field(alias="threadId", **THREAD_ID)
    message: str = Field(min_length=1, max_length=1000)
    mode: Literal["advisor", "chat"] = "chat"
    # Offers from the favorites page that the visitor added to this question. Only their own favorites are used.
    context: list[int] = Field(default_factory=list, max_length=MAX_ATTACHED)


@dataclass
class User:
    id: int
    email: str | None
    token: str


class Service:
    """Builds the graph on the first question, so the service starts even while the tool server is still starting."""

    def __init__(self, model=None, mcp_tools=None, saver=None, store=None, api=None):
        self.model, self.mcp_tools, self.graph = model, mcp_tools, None
        self.persistent = saver is None  # production: MySQL, opened in the app's lifespan
        self.saver = saver or InMemorySaver()
        self.store = store
        self.api = api or ListingsApi()
        self.turns = asyncio.Semaphore(MAX_CONCURRENT_TURNS)

    async def get_graph(self):
        if self.graph is None:
            if self.mcp_tools is None:
                client = MultiServerMCPClient(
                    {
                        "listings": {
                            "url": MCP_URL,
                            "transport": "streamable_http",
                            "auth": ContextAuth(),
                        }
                    }
                )
                self.mcp_tools = await client.get_tools()
            self.graph = build_graph(self.model or make_model(), self.mcp_tools, self.saver)
        return self.graph

    async def limit(self, user_id: int) -> None:
        """Count a message. The counter is in the shared database, so the limit holds however many instances run."""
        if not await self.store.hit(user_id, RATE_LIMIT):
            raise HTTPException(429, "Za dużo wiadomości. Poczekaj chwilę.")

    async def favorites(self, user: User) -> list[dict]:
        """The user's saved offers for the system prompt. Without them the assistant still works."""
        try:
            return [brief(item) for item in await self.api.favorites(user.token)][:30]
        except httpx.HTTPError:
            LOGGER.warning("favorites are not available")
            return []

    async def forget(self, user_id: int, thread_ids: list[str]) -> None:
        for thread_id in thread_ids:
            await self.saver.adelete_thread(thread_key(user_id, thread_id))


async def expire_loop(service: "Service") -> None:
    """Hourly: delete conversations nobody touched for EXPIRE_AFTER_DAYS (abandoned guests leave them behind)."""
    while True:
        try:
            gone = await service.store.expire(EXPIRE_AFTER_DAYS)
            for user_id, thread_id in gone:
                await service.saver.adelete_thread(thread_key(user_id, thread_id))
            if len(gone) >= EXPIRE_BATCH:
                continue  # more are waiting
        except Exception:
            LOGGER.exception("could not delete old conversations")
        await asyncio.sleep(3600)


def thread_key(user_id: int, thread_id: str) -> str:
    """The checkpoint key. It includes the user, so one user's thread id can never reach another user's conversation."""
    return f"u{user_id}:{thread_id}"


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def create_app(service: Service | None = None) -> FastAPI:
    service = service or Service()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if not service.persistent:
            yield
            return
        pool = await aiomysql.create_pool(
            **AIOMySQLSaver.parse_conn_string(DB_URL),
            autocommit=True,
            minsize=1,
            maxsize=5,
            pool_recycle=1800,  # MySQL closes idle connections; a recycled one is never half dead
            charset="utf8mb4",
            init_command="SET time_zone = '+00:00'",
        )
        service.store = ThreadStore(pool)
        await service.store.setup()
        service.saver = AIOMySQLSaver(pool)
        await service.saver.setup()
        cleaner = asyncio.create_task(expire_loop(service))
        try:
            yield
        finally:
            cleaner.cancel()
            pool.close()
            await pool.wait_closed()

    app = FastAPI(title="Listings chat", openapi_url=None, docs_url=None, lifespan=lifespan)

    async def authenticate(request: Request) -> User:
        token = request.cookies.get(COOKIE)
        if not token:
            raise HTTPException(401, "Zaloguj się lub odśwież stronę, aby korzystać z asystenta.")
        try:
            me = await service.api.me(token)
        except httpx.HTTPError:
            LOGGER.exception("the listings API did not answer the session check")
            raise HTTPException(503, "Asystent jest chwilowo niedostępny.") from None
        if me is None:
            raise HTTPException(401, "Sesja wygasła. Odśwież stronę.")
        return User(me["id"], me.get("email"), token)

    @app.get("/health", response_class=PlainTextResponse)
    async def health() -> str:
        return "ok"

    @app.post("/api/chat")
    async def chat(body: ChatRequest, user: User = Depends(authenticate)):
        await service.limit(user.id)
        try:
            graph = await service.get_graph()
        except Exception:
            LOGGER.exception("chat tools are not available")
            raise HTTPException(503, "Asystent jest chwilowo niedostępny.") from None
        if service.turns.locked():
            raise HTTPException(429, "Asystent jest teraz zajęty. Spróbuj za chwilę.")
        favorites = await service.favorites(user)
        wanted = set(body.context)
        attached = [f for f in favorites if f["id"] in wanted]
        await service.forget(
            user.id, await service.store.touch(user.id, body.thread_id, body.mode, body.message)
        )

        async def stream():
            # The MCP client reads this while it calls tools during the turn (see identity.py).
            reset = session_token.set(user.token)
            try:
                async with service.turns:
                    async for event, data in run_chat(
                        graph,
                        thread_key(user.id, body.thread_id),
                        body.message,
                        body.mode,
                        favorites,
                        attached,
                    ):
                        yield sse(event, data)
                    yield sse("done", {})
            finally:
                session_token.reset(reset)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/chat/threads")
    async def threads(
        mode: Literal["advisor", "chat"] | None = None, user: User = Depends(authenticate)
    ):
        return await service.store.list(user.id, mode)

    @app.get("/api/chat/threads/{thread_id}")
    async def thread(thread_id: ThreadId, user: User = Depends(authenticate)):
        found = await service.store.get(user.id, thread_id)
        if found is None:
            raise HTTPException(404, "Nie ma takiej rozmowy.")
        graph = await service.get_graph()
        state = await graph.aget_state(
            {"configurable": {"thread_id": thread_key(user.id, thread_id)}}
        )
        messages, suggestions = history(
            state.values.get("messages", []), await service.favorites(user)
        )
        return {**found, "messages": messages, "suggestions": suggestions}

    @app.delete("/api/chat/threads/{thread_id}", status_code=204)
    async def delete_thread(thread_id: ThreadId, user: User = Depends(authenticate)):
        if not await service.store.delete(user.id, thread_id):
            raise HTTPException(404, "Nie ma takiej rozmowy.")
        await service.forget(user.id, [thread_id])
        return Response(status_code=204)

    return app
