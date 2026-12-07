"""eval/token_preservation.py without the network: the default mode must never call the API."""

import httpx
import pytest

from desiredact.server import config
from eval import token_preservation as tp


@pytest.fixture
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network access in a test")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", boom)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", boom)


def test_cases_are_fixed_and_plant_values():
    cases = tp.build_cases()
    assert len(cases) == 30 and cases == tp.build_cases()
    assert all(c["planted"] for c in cases)
    for c in cases:
        assert all(p["text"] in c["prompt"] for p in c["planted"])


def test_default_mode_is_offline(no_network, capsys):
    assert tp.main([]) == 0
    assert "No API call made" in capsys.readouterr().out


def test_live_without_key_sends_nothing(no_network, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(config.Settings, "from_env", classmethod(lambda cls, dotenv=True: cls(groq_api_key=None)))
    assert tp.main(["--live", "--out", str(tmp_path)]) == 2
    assert "Nothing sent" in capsys.readouterr().out
    assert not any(tmp_path.iterdir())


def test_score_case():
    case = {"id": "x", "planted": [{"label": "IN_PAN", "text": "ABCPK1234F"},
                                   {"label": "UPI_ID", "text": "ritu.s@ybl"},
                                   {"label": "PERSON", "text": "Ritu"}]}
    redacted = {"ABCPK1234F", "ritu.s@ybl"}  # the name was not detected
    row = tp.score_case(case, sent=["[PAN_1]", "[UPI_1]"], restored=["[PAN_1]"],
                        reply="PAN ABCPK1234F, UPI [UPI_1]", redacted=redacted,
                        upstream_body='{"content": "PAN [PAN_1], UPI [UPI_1], Ritu"}')
    assert (row["sent"], row["restored"]) == (2, 1)
    assert (row["planted"], row["planted_redacted"], row["planted_in_reply"]) == (3, 2, 1)
    assert row["leaked_upstream"] == 0 and row["leftover_tokens"] == 1
    assert row["per_label"] == [("IN_PAN", True), ("UPI_ID", False)]


def test_live_path_with_echoing_fake_llm(monkeypatch, tmp_path):
    """Whole --live path, upstream replaced by a fake LLM that echoes the (redacted) prompt."""
    import json

    def echo(request: httpx.Request) -> httpx.Response:
        user = json.loads(request.content)["messages"][-1]["content"]
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "fake",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "Sure: " + user}}]})

    def fake_init(self):
        self._inner = httpx.MockTransport(echo)
        self.bodies = []

    monkeypatch.setattr(tp.RecordingTransport, "__init__", fake_init)
    monkeypatch.setattr(config.Settings, "from_env", classmethod(lambda cls, dotenv=True: cls(groq_api_key="test")))
    assert tp.main(["--live", "--out", str(tmp_path), "--delay", "0"]) == 0
    md = (tmp_path / "token_preservation.md").read_text()
    assert "= 100.0%" in md                                    # every token echoed back and restored
    assert "| Planted values seen in upstream requests | 0 |" in md   # nothing raw went upstream
    assert (tmp_path / "raw_token_preservation.jsonl").exists()
