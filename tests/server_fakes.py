"""A fake Groq (OpenAI-compatible) upstream for server tests."""

from __future__ import annotations

import json
from typing import Callable, List, Optional, Union

import httpx
from fastapi.testclient import TestClient

from desiredact.core.vault import VaultStore
from desiredact.server.app import create_app
from desiredact.server.config import Settings

MODEL = "test-model"


def completion(content: str, n: int = 1, reasoning: Optional[str] = None) -> dict:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1765000000,
        "model": MODEL,
        "choices": [
            {"index": i, "message": {"role": "assistant", "content": content,
                                     **({"reasoning": reasoning} if reasoning is not None else {})},
             "finish_reason": "stop"}
            for i in range(n)
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
    }


def sse_chunks(pieces: List[str], index: int = 0, finish: bool = True) -> List[dict]:
    chunks = [
        {"id": "chatcmpl-test", "object": "chat.completion.chunk", "created": 1765000000, "model": MODEL,
         "choices": [{"index": index, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]}
    ]
    for p in pieces:
        chunks.append(
            {"id": "chatcmpl-test", "object": "chat.completion.chunk", "created": 1765000000, "model": MODEL,
             "choices": [{"index": index, "delta": {"content": p}, "finish_reason": None}]}
        )
    if finish:
        chunks.append(
            {"id": "chatcmpl-test", "object": "chat.completion.chunk", "created": 1765000000, "model": MODEL,
             "choices": [{"index": index, "delta": {}, "finish_reason": "stop"}]}
        )
    return chunks


def sse_bytes(chunks: List[dict], done: bool = True) -> bytes:
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks)
    return (body + ("data: [DONE]\n\n" if done else "")).encode()


Reply = Union[str, httpx.Response, Callable[[dict], httpx.Response]]


class FakeGroq:
    """Records every upstream request body; answers with ``reply`` (text -> completion)."""

    def __init__(self, reply: Reply = "ok") -> None:
        self.reply = reply
        self.requests: List[dict] = []
        self.headers: List[httpx.Headers] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        body = json.loads(request.content)
        self.requests.append(body)
        self.headers.append(request.headers)
        reply = self.reply
        if callable(reply):
            return reply(body)
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json=completion(reply, n=body.get("n", 1)))

    @property
    def last(self) -> dict:
        return self.requests[-1]

    def sent_text(self) -> str:
        """Everything the upstream saw, as one string."""
        return json.dumps(self.requests)


def make_app(
    fake: FakeGroq,
    key: Optional[str] = "gsk_test",
    store: Optional[VaultStore] = None,
    model: str = MODEL,
    reasoning_mode: str = "drop",
):
    settings = Settings(groq_api_key=key, groq_model=model, groq_base_url="https://groq.test/openai/v1",
                        reasoning_mode=reasoning_mode)
    return create_app(settings, store=store or VaultStore(), transport=httpx.MockTransport(fake.handler))


_STARTED: List[TestClient] = []


def started_client(app) -> TestClient:
    """TestClient with the app's lifespan running (the upstream client exists only then).
    Same as ``with TestClient(app) as client:``; the conftest shuts it down after the test."""
    client = TestClient(app)
    client.__enter__()
    _STARTED.append(client)
    return client


def stop_started_clients() -> None:
    while _STARTED:
        _STARTED.pop().__exit__(None, None, None)
