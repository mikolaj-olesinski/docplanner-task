import json
import unittest

import agent
from app import Service, create_app
from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver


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


class HttpTests(unittest.TestCase):
    def client(self, script=None, limit=None):
        service = Service(
            model=ScriptedModel(script=script or [AIMessage(content="Cześć!")], calls=[]),
            mcp_tools=[search_listings],
        )
        return TestClient(create_app(service)), service

    def test_answer_streams_as_server_sent_events_and_ends_with_done(self):
        client, _ = self.client()
        response = client.post(
            "/api/chat", json={"threadId": "thread-0001", "message": "hej", "mode": "chat"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        self.assertIn("event: citations", response.text)
        self.assertTrue(response.text.rstrip().endswith("event: done\ndata: {}"))

    def test_invalid_requests_are_rejected_before_the_model_is_called(self):
        client, service = self.client()
        for body in (
            {"threadId": "short", "message": "x"},
            {"threadId": "thread-0001", "message": ""},
            {"threadId": "thread-0001", "message": "x" * 1001},
            {"threadId": "thread-0001", "message": "x", "mode": "root"},
        ):
            self.assertEqual(client.post("/api/chat", json=body).status_code, 422, body)
        self.assertIsNone(service.graph)

    def test_rate_limit(self):
        import app as app_module

        app_module.RATE_LIMIT = 2
        try:
            client, _ = self.client(script=[AIMessage(content="a")] * 3)
            codes = [
                client.post(
                    "/api/chat", json={"threadId": "thread-0001", "message": "x"}
                ).status_code
                for _ in range(3)
            ]
        finally:
            app_module.RATE_LIMIT = 20
        self.assertEqual(codes, [200, 200, 429])

    def test_health(self):
        client, _ = self.client()
        self.assertEqual(client.get("/health").text, "ok")


if __name__ == "__main__":
    unittest.main()
