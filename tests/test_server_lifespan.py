"""The upstream AsyncClient lives exactly as long as the app's lifespan.

The upstream here is a real HTTP/1.1 keep-alive server on localhost, reached through httpx's
normal connection pool, so connections stay open between requests. A client created on one
event loop and reused on another fails on such a pooled connection with "Event loop is closed".
MockTransport has no connections and cannot show this.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from fastapi.testclient import TestClient

from desiredact.core.vault import VaultStore
from desiredact.server.app import create_app
from desiredact.server.config import Settings

from .server_fakes import completion


class _EchoGroq(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keep-alive: the connection stays open after each reply
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append({"peer": self.client_address, "body": body})
        data = json.dumps(completion("Noted: " + body["messages"][-1]["content"])).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # keep test output quiet
        pass


@pytest.fixture
def groq_server():
    _EchoGroq.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _EchoGroq)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, _EchoGroq.seen
    server.shutdown()
    server.server_close()


def make_app(server):
    host, port = server.server_address
    settings = Settings(groq_api_key="gsk_test", groq_base_url=f"http://{host}:{port}/openai/v1")
    return create_app(settings, store=VaultStore(), transport=httpx.AsyncHTTPTransport())


PROMPTS = [
    "My PAN is ABCPK1234F, write a refund request",
    "Call me on 98450 12345 tomorrow",
    "Send it to ritvik@okhdfcbank please",
]
VALUES = ["ABCPK1234F", "98450 12345", "ritvik@okhdfcbank"]


def test_three_sequential_requests_through_one_client(analyzer, groq_server):
    server, seen = groq_server
    app = make_app(server)
    with TestClient(app) as client:
        for prompt, value in zip(PROMPTS, VALUES):
            r = client.post("/v1/chat/completions", headers={"X-Session-Id": "lifespan"},
                            json={"messages": [{"role": "user", "content": prompt}]})
            assert r.status_code == 200, r.text
            assert value in r.json()["choices"][0]["message"]["content"]
    assert len(seen) == 3
    assert len({s["peer"] for s in seen}) == 1, "requests should reuse one kept-alive connection"
    sent = json.dumps([s["body"] for s in seen])
    assert not any(v in sent for v in VALUES)


def test_client_is_created_at_startup_and_closed_at_shutdown(groq_server):
    app = make_app(groq_server[0])
    assert app.state.http is None
    with TestClient(app):
        http = app.state.http
        assert isinstance(http, httpx.AsyncClient) and not http.is_closed
    assert http.is_closed and app.state.http is None


def test_unstarted_app_fails_clearly(analyzer, groq_server):
    client = TestClient(make_app(groq_server[0]))  # no `with`: the lifespan never runs
    with pytest.raises(RuntimeError, match="with TestClient"):
        client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "hi"}]})
