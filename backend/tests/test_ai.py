"""Assistente de IA com um cliente Anthropic simulado (não chama a API real)."""

import json
from types import SimpleNamespace as NS

from app.services import ai


class FakeStream:
    def __init__(self, events, final, captured):
        self.events, self.final, self.captured = events, final, captured

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        async def gen():
            for e in self.events:
                yield e
        return gen()

    async def get_final_message(self):
        return self.final


def fake_client(events, stop_reason="end_turn", captured=None):
    captured = captured if captured is not None else {}

    def stream(**kwargs):
        captured.update(kwargs)
        final = NS(stop_reason=stop_reason, usage=NS(input_tokens=10, output_tokens=5, cache_read_input_tokens=0))
        return FakeStream(events, final, captured)

    return NS(beta=NS(messages=NS(stream=stream)))


def delta(text):
    return NS(type="content_block_delta", delta=NS(type="text_delta", text=text))


def parse_sse(body: str):
    out = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_ask_streams_answer(client, monkeypatch):
    captured: dict = {}
    events = [delta("Envie o header "), NS(type="content_block_start", content_block=NS(type="fallback")), delta("Use o header `token`.")]
    monkeypatch.setattr(ai, "get_client", lambda: fake_client(events, captured=captured))
    monkeypatch.setattr("app.routers.public.AI_ENABLED", True)
    r = client.post("/api/public/projects/nimbus-crm/ask", json={
        "question": "Como faço a autenticação?",
        "history": [{"role": "assistant", "content": "oi"}, {"role": "user", "content": "Olá"}, {"role": "assistant", "content": "Como posso ajudar?"}],
    })
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(r.text)
    kinds = [e for e, _ in events]
    assert kinds[0] == "sources" and kinds[-1] == "done" and "reset" in kinds
    assert any(s["title"] == "Autenticação" for s in events[0][1])
    # parâmetros enviados ao Claude
    assert captured["model"] == "claude-opus-5-5"
    assert captured["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in captured["betas"]
    assert captured["system"][1]["cache_control"] == {"type": "ephemeral"}
    assert "reference/criar-cliente" in captured["system"][1]["text"]
    msgs = captured["messages"]
    assert msgs[0]["role"] == "user" and msgs[-1]["content"] == "Como faço a autenticação?"
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]


def test_ask_refusal(client, monkeypatch):
    monkeypatch.setattr(ai, "get_client", lambda: fake_client([], stop_reason="refusal"))
    monkeypatch.setattr("app.routers.public.AI_ENABLED", True)
    events = parse_sse(client.post("/api/public/projects/nimbus-crm/ask", json={"question": "algo"}).text)
    assert events[-1][0] == "error"
