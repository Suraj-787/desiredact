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
    assert "Planted values seen in upstream requests: 0." in md   # nothing raw went upstream
    assert "| engaged | 30 |" in md
    assert (tmp_path / "raw_token_preservation.jsonl").exists()


@pytest.mark.parametrize("reply, cls", [
    ("I\u2019m sorry, but I can\u2019t comply with that.", "refused"),     # curly apostrophes
    ("I'm sorry, but I can't help with that.", "refused"),
    ("Sure! Could you please provide the actual names you'd like me to sort?", "needs_real_value"),
    ("Replace `[PAN_1]` with the actual values you want to store.", "needs_real_value"),
    ("Your PAN is ABCPK1234F and your UPI ID is ritu.s@ybl.", "engaged"),
    ("| Field | Value |\n|---|---|\n| Name | Ritu Sharma |", "engaged"),
])
def test_classify_reply(reply, cls):
    assert tp.classify_reply(reply)[0] == cls


def _row(i, cls, sent, restored, redacted, back):
    return {"id": f"tp-{i:02d}", "sent": sent, "restored": restored, "planted": redacted,
            "planted_redacted": redacted, "planted_in_reply": back, "leaked_upstream": 0,
            "leftover_tokens": 0, "per_label": [("IN_PAN", True)] * back, "class": cls,
            "class_cue": "" if cls == "engaged" else "cue"}


def test_report_splits_engaged_from_the_rest(tmp_path):
    rows = [_row(1, "engaged", 2, 2, 2, 2), _row(2, "engaged", 3, 2, 3, 2),
            _row(3, "refused", 4, 0, 4, 0), _row(4, "needs_real_value", 1, 0, 1, 0)]
    raw = [{"id": r["id"], "prompt": "p", "reply": "r", "report": {}} for r in rows]
    md = tp.write_report(rows, raw, tmp_path, "test")
    assert "| refused | 1 |" in md and "| needs_real_value | 1 |" in md and "| engaged | 2 |" in md
    assert "| Token preservation (restored / sent) | 4/10 = 40.0% | 4/5 = 80.0% |" in md
    assert "| tp-03 | refused | cue | 0/4 | 0/4 | pending |" in md
    lines = (tmp_path / "raw_token_preservation.jsonl").read_text().splitlines()
    assert all('"manual_review": "pending"' in line for line in lines)


def test_session_ids_do_not_look_like_case_ids():
    case_ids = {c["id"] for c in tp.build_cases()}
    for _ in range(50):
        sid = tp.new_session_id()
        assert not sid.startswith("tp-")
        assert not any(cid in sid for cid in case_ids)
