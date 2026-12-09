import asyncio
import json
import os
import unittest
import uuid

import agent
import httpx
from api import ListingsApi
from app import Service, create_app
from fastapi.testclient import TestClient
from identity import ContextAuth, session_token
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from store import MAX_THREADS_PER_USER, MemoryThreadStore, ThreadStore

TEST_DB_URL = os.environ.get("CHAT_TEST_DB_URL") or os.environ.get("CHAT_DB_URL")


class ScriptedModel(BaseChatModel):
    """Answers with the next prepared message and records the system prompt and history it was given."""

    script: list
    calls: list = []

    @property
    def _llm_type(self):
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(messages)
        return ChatResult(generations=[ChatGeneration(message=self.script.pop(0))])


class StreamingModel(ScriptedModel):
    """Streams each prepared answer in 3-character chunks, so markers can be cut in the middle."""

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        from langchain_core.messages import AIMessageChunk
        from langchain_core.outputs import ChatGenerationChunk

        message = self.script.pop(0)
        self.calls.append(messages)
        pieces = [message.content[i : i + 3] for i in range(0, len(message.content), 3)] or [""]
        for i, piece in enumerate(pieces):
            last = i == len(pieces) - 1
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content=piece,
                    tool_call_chunks=[
                        {
                            "name": c["name"],
                            "args": json.dumps(c["args"]),
                            "id": c["id"],
                            "index": n,
                        }
                        for n, c in enumerate(message.tool_calls if last else [])
                    ],
                )
            )


def streaming_graph(script):
    model = StreamingModel(script=script, calls=[])
    return model, agent.build_graph(model, [search_listings], InMemorySaver())


def call(name, args, id="c1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": id}])


@tool
def search_listings(district: str | None = None) -> str:
    """Search."""
    return json.dumps(
        {
            "total": 1,
            "listings": [
                {"id": 12, "title": "Dwa pokoje", "district": "Podgórze", "url": "/oferty/12"}
            ],
        }
    )


def make_graph(script):
    model = ScriptedModel(script=script, calls=[])
    return model, agent.build_graph(model, [search_listings], InMemorySaver())


async def collect(graph, message="cześć", mode="chat", thread="t-1"):
    return [e async for e in agent.run_chat(graph, thread, message, mode)]


@tool
def priced_search() -> str:
    """Search."""
    return json.dumps(
        {
            "listings": [
                {
                    "id": 12,
                    "title": "Dwa pokoje",
                    "district": "Podgórze",
                    "price_pln": 500000,
                    "area_m2": 40,
                    "rooms": 2,
                    "url": "/oferty/12",
                }
            ]
        }
    )


class RenderTests(unittest.IsolatedAsyncioTestCase):
    def graph(self, script):
        model = ScriptedModel(script=script, calls=[])
        return model, agent.build_graph(model, [priced_search], InMemorySaver())

    async def test_render_shows_blocks_ends_the_turn_and_takes_numbers_from_tools(self):
        render = call(
            "render",
            {
                "blocks": [
                    {"type": "text", "markdown": "Najtańsze:"},
                    {"type": "offers", "ids": [12, 99], "columns": ["price", "price_m2", "bogus"]},
                    {"type": "table", "columns": ["A", "B"], "rows": [["1", "[#12]"]]},
                ],
                "options": ["Zawęź", "Pokaż podobne"],
            },
            id="r1",
        )
        model, graph = self.graph([call("priced_search", {}), render])
        events = await collect(graph)
        self.assertEqual(len(model.calls), 2)  # no model call after render
        names = [e for e, _ in events]
        self.assertEqual(names, ["tool", "tool", "blocks", "suggestions", "citations"])
        blocks = dict(events)["blocks"]["blocks"]
        self.assertEqual(blocks[1]["columns"], ["price", "price_m2"])
        self.assertEqual(
            [(r["id"], r["price_m2"]) for r in blocks[1]["rows"]], [(12, 12500)]
        )  # #99 dropped
        self.assertEqual(dict(events)["suggestions"], {"options": ["Zawęź", "Pokaż podobne"]})
        self.assertEqual([x["id"] for x in dict(events)["citations"]["listings"]], [12])

    async def test_a_broken_render_call_is_answered_with_an_error_and_the_model_retries(self):
        bad = call(
            "render", {"blocks": [{"type": "table", "columns": ["A"], "rows": [["1", "2"]]}]}
        )
        model, graph = self.graph([bad, AIMessage(content="Zwykły tekst.")])
        events = await collect(graph)
        self.assertEqual(len(model.calls), 2)
        self.assertNotIn("blocks", [e for e, _ in events])

    async def test_history_restores_the_rendered_answer(self):
        render = call(
            "render",
            {
                "blocks": [{"type": "offers", "ids": [12]}, {"type": "bullets", "items": ["a"]}],
                "options": ["tak"],
            },
            id="r1",
        )
        _, graph = self.graph([call("priced_search", {}), render])
        await collect(graph)
        state = await graph.aget_state({"configurable": {"thread_id": "t-1"}})
        shown, suggestions = agent.history(state.values["messages"])
        self.assertEqual([m["role"] for m in shown], ["user", "assistant"])
        self.assertEqual([b["type"] for b in shown[1]["blocks"]], ["offers", "bullets"])
        self.assertEqual(shown[1]["blocks"][0]["rows"][0]["price_m2"], 12500)
        self.assertEqual([x["id"] for x in shown[1]["cited"]], [12])
        self.assertEqual(suggestions, ["tak"])


class GraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_result_flows_back_and_cited_offer_is_verified(self):
        _, graph = make_graph(
            [
                call("search_listings", {"district": "Podgórze"}),
                AIMessage(content="Polecam [#12] i [#99]."),
            ]
        )
        events = await collect(graph)
        names = [e for e, _ in events]
        self.assertEqual(names[0], "tool")
        self.assertEqual(events[-1][0], "citations")
        cited = events[-1][1]
        self.assertEqual([x["id"] for x in cited["listings"]], [12])
        self.assertEqual(
            cited["unverified"], [99]
        )  # never shown by a tool, so it must not become a link

    async def test_options_line_becomes_buttons_and_is_never_shown(self):
        _, graph = streaming_graph(
            [AIMessage(content="Jaki budżet?\n[[opcje: do 600 tys. | pomiń]]")]
        )
        events = await collect(graph, mode="advisor")
        text = "".join(d["text"] for e, d in events if e == "token")
        self.assertEqual(text.strip(), "Jaki budżet?")
        self.assertIn(("suggestions", {"options": ["do 600 tys.", "pomiń"]}), events)

    async def test_a_lone_bracket_in_the_answer_is_not_lost(self):
        _, graph = streaming_graph([AIMessage(content="Cena [w PLN] i 2[")])
        text = "".join(d["text"] for e, d in await collect(graph) if e == "token")
        self.assertEqual(text, "Cena [w PLN] i 2[")

    async def test_mode_selects_the_prompt_and_profile_survives_in_state(self):
        model, graph = make_graph(
            [
                call("set_profile", {"max_price": 600000}),
                AIMessage(content="Ok, ile pokoi?"),
                AIMessage(content="Dalej."),
            ]
        )
        await collect(graph, mode="advisor")
        self.assertIn("Mode: advisor", model.calls[0][0].content)
        self.assertNotIn("max_price", model.calls[0][0].content)
        self.assertIn(
            '"max_price": 600000', model.calls[1][0].content
        )  # the profile reaches the next model call
        await collect(graph, message="dwa pokoje", mode="chat")
        self.assertIn("Mode: conversation", model.calls[2][0].content)
        self.assertIn('"max_price": 600000', model.calls[2][0].content)  # and the next turn

    async def test_history_is_trimmed_but_starts_on_a_user_message(self):
        model, graph = make_graph([AIMessage(content=str(i)) for i in range(20)])
        for i in range(12):
            await collect(graph, message=f"pytanie {i}")
        sent = model.calls[-1][1:]
        self.assertLessEqual(len(sent), agent.MAX_HISTORY)
        self.assertEqual(sent[0].type, "human")

    async def test_a_model_failure_ends_the_stream_with_an_error_event(self):
        class Broken(ScriptedModel):
            def _generate(self, *a, **k):
                raise RuntimeError("provider down")

        graph = agent.build_graph(Broken(script=[], calls=[]), [search_listings], InMemorySaver())
        events = await collect(graph)
        self.assertEqual([e for e, _ in events], ["error"])

    async def test_several_tool_calls_in_one_step_do_not_break_the_turn(self):
        calls = AIMessage(
            content="",
            tool_calls=[
                {"name": "set_profile", "args": {"max_price": 700000}, "id": "a"},
                {"name": "search_listings", "args": {}, "id": "b"},
            ],
        )
        _, graph = make_graph([calls, AIMessage(content="Mam [#12].")])
        events = await collect(graph, mode="advisor")
        self.assertNotIn("error", [e for e, _ in events])
        self.assertEqual([x["id"] for x in events[-1][1]["listings"]], [12])

    async def test_a_thread_left_with_an_unanswered_tool_call_still_works(self):
        model, graph = make_graph([AIMessage(content="Dalej.")])
        config = {"configurable": {"thread_id": "t-broken"}}
        await graph.aupdate_state(
            config, {"messages": [("user", "hej"), call("search_listings", {}, "lost")]}
        )
        events = await collect(graph, message="jeszcze raz", thread="t-broken")
        self.assertNotIn("error", [e for e, _ in events])
        sent = model.calls[0]
        self.assertEqual(
            [m.type for m in sent[1:]], ["human", "ai", "tool", "human"]
        )  # the gap was closed

    async def test_text_before_a_lookup_is_reset_and_citations_use_the_final_answer(self):
        lookup = AIMessage(
            content="Już szukam.", tool_calls=[{"name": "search_listings", "args": {}, "id": "x"}]
        )
        _, graph = streaming_graph(
            [
                lookup,
                AIMessage(content="Polecam [#12].\n[[opcje: Zawęź wyszukiwanie | Pokaż podobne]]"),
            ]
        )
        events = await collect(graph)
        order = [e for e, _ in events if e in ("token", "reset")]
        self.assertEqual(order.count("reset"), 1)
        self.assertEqual(
            order[order.index("reset") - 1], "token"
        )  # the first text was shown, then taken back
        self.assertEqual(
            events[-1][1]["listings"][0]["id"], 12
        )  # buttons after results no longer hide the cards
        self.assertEqual([e for e, _ in events if e == "suggestions"], ["suggestions"])

    def test_tool_payload_accepts_text_blocks(self):
        message = ToolMessage(
            content=[{"type": "text", "text": '{"id": 1, "title": "x"}'}], tool_call_id="1"
        )
        found = {}
        agent.collect_offers(agent.tool_payload(message), found)
        self.assertEqual(list(found), [1])


FAVORITE = {
    "id": 7,
    "title": "Ulubiona kawalerka",
    "district": "Krowodrza",
    "pricePln": 400000,
    "areaM2": 30,
    "rooms": 1,
}
USERS = {
    "tok-anna": {"id": 1, "email": "anna@example.test", "isGuest": False},
    "tok-bob": {"id": 2, "email": None, "isGuest": True},
}


def fake_api(favorites=None, seen=None):
    """The listings API as the chat sees it: it knows two sessions and answers only for them."""

    def handler(request: httpx.Request) -> httpx.Response:
        token = request.headers.get("cookie", "").removeprefix("listings_session=")
        if seen is not None:
            seen.append((request.url.path, token))
        if token not in USERS:
            return httpx.Response(401, json={"title": "No session"})
        if request.url.path == "/api/me":
            return httpx.Response(200, json=USERS[token])
        if request.url.path == "/api/me/favorites":
            return httpx.Response(
                200, json=favorites.get(token, []) if favorites is not None else []
            )
        return httpx.Response(404, json={})

    return ListingsApi(
        httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://api")
    )


@tool
async def whoami() -> str:
    """Return the token the MCP server would receive."""
    return json.dumps({"token": session_token.get()})


class HttpTests(unittest.TestCase):
    def client(self, script=None, favorites=None, seen=None, tools=None, token="tok-anna"):
        model = ScriptedModel(script=script or [AIMessage(content="Cześć!")] * 8, calls=[])
        service = Service(
            model=model,
            mcp_tools=tools or [search_listings],
            saver=InMemorySaver(),
            store=MemoryThreadStore(),
            api=fake_api(favorites, seen),
        )
        client = TestClient(create_app(service))
        if token:
            client.cookies.set("listings_session", token)
        return client, service, model

    def ask(self, client, text="hej", thread="thread-0001", mode="chat"):
        return client.post("/api/chat", json={"threadId": thread, "message": text, "mode": mode})

    def test_answer_streams_as_server_sent_events_and_ends_with_done(self):
        client, _, _ = self.client()
        response = self.ask(client)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        self.assertIn("event: citations", response.text)
        self.assertTrue(response.text.rstrip().endswith("event: done\ndata: {}"))

    def test_every_endpoint_needs_a_valid_session(self):
        client, service, _ = self.client(token=None)
        self.assertEqual(self.ask(client).status_code, 401)
        self.assertEqual(client.get("/api/chat/threads").status_code, 401)
        client.cookies.set("listings_session", "forged")
        self.assertEqual(self.ask(client).status_code, 401)
        self.assertEqual(client.delete("/api/chat/threads/thread-0001").status_code, 401)
        self.assertIsNone(service.graph)  # nothing reached the model

    def test_invalid_requests_are_rejected_before_the_model_is_called(self):
        client, service, _ = self.client()
        for body in (
            {"threadId": "short", "message": "x"},
            {"threadId": "thread-0001", "message": ""},
            {"threadId": "thread-0001", "message": "x" * 1001},
            {"threadId": "thread-0001", "message": "x", "mode": "root"},
        ):
            self.assertEqual(client.post("/api/chat", json=body).status_code, 422, body)
        self.assertIsNone(service.graph)

    def test_rate_limit_counts_per_user(self):
        import app as app_module

        app_module.RATE_LIMIT = 2
        try:
            client, _, _ = self.client()
            codes = [self.ask(client, "x").status_code for _ in range(3)]
            client.cookies.set("listings_session", "tok-bob")
            codes.append(self.ask(client, "x").status_code)  # another user has their own allowance
        finally:
            app_module.RATE_LIMIT = 20
        self.assertEqual(codes, [200, 200, 429, 200])

    def test_a_busy_assistant_refuses_new_turns_instead_of_queueing_them(self):
        client, service, _ = self.client()
        service.turns = asyncio.Semaphore(0)  # every slot is taken
        self.assertEqual(self.ask(client).status_code, 429)
        self.assertEqual(client.get("/api/chat/threads").status_code, 200)  # reading still works

    def test_an_exhausted_budget_gets_its_own_message(self):
        self.assertIn(
            "Limit kosztów",
            agent.error_message(RuntimeError("Budget has been exceeded! Max budget: 5.0")),
        )
        self.assertIn("chwilowo niedostępny", agent.error_message(RuntimeError("provider down")))

    def test_health_needs_no_session(self):
        client, _, _ = self.client(token=None)
        self.assertEqual(client.get("/health").text, "ok")

    def test_conversations_are_listed_restored_and_deleted(self):
        offer_call = call("search_listings", {})
        client, _, _ = self.client(
            script=[
                offer_call,
                AIMessage(content="Polecam [#12] oraz [#99]."),
                AIMessage(content="Dalej?\n[[opcje: tak | nie]]"),
            ]
        )
        self.ask(
            client,
            "Szukam   mieszkania w Podgórzu, najlepiej z balkonem i garażem pod blokiem, proszę",
        )
        self.ask(client, "dzięki", thread="thread-0002", mode="advisor")

        listed = client.get("/api/chat/threads").json()
        self.assertEqual(
            [t["threadId"] for t in listed], ["thread-0002", "thread-0001"]
        )  # newest first
        self.assertEqual(
            listed[1]["title"],
            "Szukam mieszkania w Podgórzu, najlepiej z balkonem i garażem p"[:60],
        )
        self.assertEqual(
            [t["threadId"] for t in client.get("/api/chat/threads?mode=chat").json()],
            ["thread-0001"],
        )

        restored = client.get("/api/chat/threads/thread-0001").json()
        self.assertEqual(
            [(m["role"], m["text"]) for m in restored["messages"]],
            [
                (
                    "user",
                    "Szukam   mieszkania w Podgórzu, najlepiej z balkonem i garażem pod blokiem, proszę",
                ),
                ("assistant", "Polecam [#12] oraz [#99]."),
            ],
        )
        self.assertEqual(
            [x["id"] for x in restored["messages"][1]["cited"]], [12]
        )  # #99 was never returned by a tool
        advisor = client.get("/api/chat/threads/thread-0002").json()
        self.assertEqual(advisor["suggestions"], ["tak", "nie"])
        self.assertEqual(advisor["mode"], "advisor")

        self.assertEqual(client.delete("/api/chat/threads/thread-0001").status_code, 204)
        self.assertEqual(client.get("/api/chat/threads/thread-0001").status_code, 404)
        self.assertEqual(client.delete("/api/chat/threads/thread-0001").status_code, 404)
        self.assertEqual(
            [t["threadId"] for t in client.get("/api/chat/threads").json()], ["thread-0002"]
        )

    def test_one_user_cannot_read_or_delete_or_continue_anothers_conversation(self):
        client, service, model = self.client(
            script=[AIMessage(content="Tajne.")] + [AIMessage(content="Moje.")] * 3
        )
        self.ask(client, "sekret")
        client.cookies.set("listings_session", "tok-bob")
        self.assertEqual(client.get("/api/chat/threads").json(), [])
        self.assertEqual(client.get("/api/chat/threads/thread-0001").status_code, 404)
        self.assertEqual(client.delete("/api/chat/threads/thread-0001").status_code, 404)
        self.ask(
            client, "moje pytanie"
        )  # the same thread id, another user: a separate conversation
        sent = [m.content for m in model.calls[-1] if m.type == "human"]
        self.assertEqual(sent, ["moje pytanie"])
        client.cookies.set("listings_session", "tok-anna")
        self.assertEqual(
            client.get("/api/chat/threads/thread-0001").json()["messages"][0]["text"], "sekret"
        )

    def test_old_conversations_beyond_the_limit_are_dropped(self):
        import store as store_module

        store_module.MAX_THREADS_PER_USER = 2
        try:
            client, _, _ = self.client()
            for n in range(3):
                self.ask(client, f"pytanie {n}", thread=f"thread-000{n}")
        finally:
            store_module.MAX_THREADS_PER_USER = 30
        self.assertEqual(
            [t["threadId"] for t in client.get("/api/chat/threads").json()],
            ["thread-0002", "thread-0001"],
        )
        self.assertEqual(client.get("/api/chat/threads/thread-0000").status_code, 404)

    def test_favorites_reach_the_system_prompt_and_may_be_cited(self):
        favorites = {"tok-anna": [{**FAVORITE, "mainPhoto": None}]}
        client, _, model = self.client(
            script=[
                AIMessage(content="Twoja ulubiona to [#7]."),
                AIMessage(content="Nic nie mam."),
            ],
            favorites=favorites,
        )
        response = self.ask(client, "co lubię?")
        system = model.calls[0][0].content
        self.assertIn("favorites (1)", system)
        self.assertIn("[#7] Ulubiona kawalerka", system)
        self.assertIn(
            '"id": 7', response.text
        )  # the favorite is a known offer, so the citation is verified
        client.cookies.set("listings_session", "tok-bob")
        self.ask(client, "a ja?", thread="thread-0009")
        self.assertIn("no favorites saved", model.calls[1][0].content)

    def test_attached_offers_reach_the_prompt_only_when_they_are_the_users_favorites(self):
        other = {**FAVORITE, "id": 9, "title": "Druga ulubiona", "mainPhoto": None}
        favorites = {"tok-anna": [{**FAVORITE, "mainPhoto": None}, other]}
        client, _, model = self.client(favorites=favorites)
        response = client.post(
            "/api/chat",
            json={
                "threadId": "thread-0001",
                "message": "porównaj",
                "mode": "chat",
                "context": [9, 123],
            },
        )
        self.assertEqual(response.status_code, 200)
        system = model.calls[0][0].content
        self.assertIn("attached these offers", system)
        self.assertIn("[#9] Druga ulubiona", system.split("attached these offers")[1])
        self.assertNotIn("[#7]", system.split("attached these offers")[1])  # not attached
        self.assertNotIn("#123", system)  # not a favorite of this user
        self.ask(client, "bez kontekstu", thread="thread-0002")
        self.assertNotIn("attached these offers", model.calls[1][0].content)

    def test_too_many_attached_offers_are_rejected(self):
        client, _, model = self.client()
        response = client.post(
            "/api/chat",
            json={
                "threadId": "thread-0001",
                "message": "x",
                "mode": "chat",
                "context": [1, 2, 3, 4, 5, 6],
            },
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(model.calls, [])

    def test_the_users_token_reaches_tools_through_the_context_not_through_arguments(self):
        client, _, model = self.client(
            script=[call("whoami", {}), AIMessage(content="Gotowe.")], tools=[whoami]
        )
        self.ask(client)
        tool_message = [m for m in model.calls[1] if m.type == "tool"][0]
        self.assertEqual(json.loads(tool_message.content), {"token": "tok-anna"})
        self.assertIsNone(session_token.get())  # the turn does not leak it

    def test_the_mcp_client_sends_the_token_as_a_header(self):
        request = httpx.Request("POST", "http://mcp/mcp")
        self.assertNotIn("x-session-token", next(ContextAuth().auth_flow(request)).headers)
        reset = session_token.set("tok-anna")
        try:
            self.assertEqual(
                next(ContextAuth().auth_flow(httpx.Request("POST", "http://mcp/mcp"))).headers[
                    "x-session-token"
                ],
                "tok-anna",
            )
        finally:
            session_token.reset(reset)

    @unittest.skipUnless(
        TEST_DB_URL, "needs MySQL: set CHAT_TEST_DB_URL (or run inside the chat container)"
    )
    def test_history_survives_a_restart_of_the_service(self):
        import app as app_module

        thread = "restart-" + uuid.uuid4().hex
        app_module.DB_URL = TEST_DB_URL

        def start():
            service = Service(
                model=ScriptedModel(script=[AIMessage(content="Pamiętam.")], calls=[]),
                mcp_tools=[search_listings],
                api=fake_api(),
            )
            client = TestClient(create_app(service))
            client.cookies.set("listings_session", "tok-anna")
            return client

        with start() as client:
            self.ask(client, "zapamiętaj to", thread=thread)
        with start() as client:  # a new process, the same database
            restored = client.get(f"/api/chat/threads/{thread}").json()
            self.assertEqual(
                [m["text"] for m in restored["messages"]], ["zapamiętaj to", "Pamiętam."]
            )
            client.delete(f"/api/chat/threads/{thread}")


class StoreContract:
    """Behaviour every thread store must have; the in-memory one and the MySQL one run the same tests."""

    async def make_store(self):
        raise NotImplementedError

    async def test_threads_are_listed_newest_first_per_user_and_mode(self):
        store = await self.make_store()
        user = uuid.uuid4().int % 10**9
        await store.touch(user, "aaaaaaaa-1", "chat", "  first   question  ")
        await store.touch(user, "aaaaaaaa-2", "advisor", "second")
        await store.touch(user, "aaaaaaaa-1", "chat", "ignored: the title stays")
        listed = await store.list(user)
        self.assertEqual([t["threadId"] for t in listed], ["aaaaaaaa-1", "aaaaaaaa-2"])
        self.assertEqual(listed[0]["title"], "first question")
        self.assertEqual([t["threadId"] for t in await store.list(user, "advisor")], ["aaaaaaaa-2"])
        self.assertEqual(await store.list(user + 1), [])
        self.assertEqual((await store.get(user, "aaaaaaaa-2"))["mode"], "advisor")
        self.assertIsNone(await store.get(user + 1, "aaaaaaaa-2"))

    async def test_the_oldest_threads_beyond_the_limit_are_dropped_and_reported(self):
        store = await self.make_store()
        user = uuid.uuid4().int % 10**9
        dropped = []
        for n in range(MAX_THREADS_PER_USER + 2):
            dropped += await store.touch(user, f"thread-{n:04d}", "chat", f"q{n}")
        self.assertEqual(sorted(dropped), ["thread-0000", "thread-0001"])
        self.assertEqual(len(await store.list(user)), MAX_THREADS_PER_USER)

    async def test_delete_reports_whether_a_thread_existed(self):
        store = await self.make_store()
        user = uuid.uuid4().int % 10**9
        await store.touch(user, "thread-0001", "chat", "q")
        self.assertTrue(await store.delete(user, "thread-0001"))
        self.assertFalse(await store.delete(user, "thread-0001"))

    async def test_hits_are_counted_per_user_and_refused_over_the_limit(self):
        store = await self.make_store()
        user = uuid.uuid4().int % 10**9
        results = [await store.hit(user, 3) for _ in range(5)]
        self.assertEqual(results, [True, True, True, False, False])
        self.assertTrue(await store.hit(user + 1, 3))


class MemoryStoreTests(StoreContract, unittest.IsolatedAsyncioTestCase):
    async def make_store(self):
        return MemoryThreadStore()


@unittest.skipUnless(
    TEST_DB_URL, "needs MySQL: set CHAT_TEST_DB_URL (or run inside the chat container)"
)
class MySqlStoreTests(StoreContract, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import aiomysql
        from langgraph.checkpoint.mysql.aio import AIOMySQLSaver

        self.pool = await aiomysql.create_pool(
            **AIOMySQLSaver.parse_conn_string(TEST_DB_URL),
            autocommit=True,
            init_command="SET time_zone = '+00:00'",
        )

    async def asyncTearDown(self):
        self.pool.close()
        await self.pool.wait_closed()

    async def make_store(self):
        store = ThreadStore(self.pool)
        await store.setup()
        return store

    async def test_idle_threads_expire_and_are_reported_for_the_checkpoint_cleanup(self):
        store = await self.make_store()
        user = uuid.uuid4().int % 10**9
        await store.touch(user, "thread-old1", "chat", "old")
        await store.touch(user, "thread-new1", "chat", "new")
        await store._run(
            "UPDATE chat_threads SET updated_at = CURRENT_TIMESTAMP(3) - INTERVAL 40 DAY "
            "WHERE user_id = %s AND thread_id = 'thread-old1'",
            (user,),
        )
        gone = await store.expire(30)
        self.assertIn((user, "thread-old1"), gone)
        self.assertNotIn((user, "thread-new1"), gone)
        self.assertEqual([t["threadId"] for t in await store.list(user)], ["thread-new1"])
        await store.delete(user, "thread-new1")


if __name__ == "__main__":
    unittest.main()
