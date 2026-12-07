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


def test_score_case_counts_undetected_values_as_leaked():
    case = {"id": "x", "planted": [{"label": "IN_PAN", "text": "ABCPK1234F"},
                                   {"label": "UPI_ID", "text": "ritu.s@ybl"},
                                   {"label": "PERSON", "text": "Ritu"}]}
    redacted = {"ABCPK1234F", "ritu.s@ybl"}  # the name was not detected, so it went upstream
    row = tp.score_case(case, sent=["[PAN_1]", "[UPI_1]"], restored=["[PAN_1]"],
                        reply="PAN ABCPK1234F, UPI [UPI_1]", redacted=redacted,
                        upstream_bodies=['{"messages": [{"content": "PAN [PAN_1], UPI [UPI_1], Ritu"}]}'])
    assert (row["sent"], row["restored"]) == (2, 1)
    assert (row["planted"], row["planted_redacted"], row["planted_in_reply"]) == (3, 2, 1)
    assert row["leaked_upstream"] == 1 and row["leaked_although_redacted"] == 0
    assert [(v["label"], v["leaked"]) for v in row["values"]] == [("IN_PAN", False), ("UPI_ID", False), ("PERSON", True)]
    assert row["leftover_tokens"] == 1


@pytest.mark.parametrize("value, body", [
    ("AP 07 A 9287", "the car ap07a9287 hit me"),             # case and spaces
    ("+91 98450 12345", "call 98450-12345"),                  # +91 and dashes
    ("98450 12345", "call +919845012345"),                    # +91 only in the body
    ("(+91) 98450-12345", "9845012345"),                      # parentheses
    ("प्रिया शर्मा", "\u092a\u094d\u0930\u093f\u092f\u093e \u0936\u0930\u094d\u092e\u093e"),  # JSON-escaped body
])
def test_leak_check_normalises(value, body):
    import json
    assert tp.is_leaked(value, [json.dumps({"messages": [{"content": body}]})])


def test_leak_check_not_fooled_by_tokens():
    assert not tp.is_leaked("ABCPK1234F", ['{"messages": [{"content": "PAN [PAN_1]"}]}'])
    row = tp.score_case({"id": "x", "planted": [{"label": "IN_PAN", "text": "ABCPK1234F"}]}, [], [], "",
                        set(), None)
    assert row["leaked_upstream"] is None  # --url: bodies not captured, so not checked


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
    assert "leaked although redacted: 0 (should be 0)" in md   # redacted values never go upstream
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
    values = [{"label": "IN_PAN", "text": "ABCPK1234F", "redacted": True, "in_reply": k < back, "leaked": False}
              for k in range(redacted)]
    return {"id": f"tp-{i:02d}", "sent": sent, "restored": restored, "planted": redacted,
            "planted_redacted": redacted, "planted_in_reply": back, "leaked_upstream": 0,
            "leaked_although_redacted": 0, "leftover_tokens": 0, "values": values, "class": cls,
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


def _echo_transport(monkeypatch):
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


def test_undetected_value_is_reported_as_leaked(analyzer, monkeypatch, tmp_path):
    """A planted value the detector cannot see must show up as leaked in the live report."""
    import csv
    from fastapi.testclient import TestClient

    from desiredact.core.vault import VaultStore
    from desiredact.server.app import create_app

    undetectable = "QX 7 ZZ 42"  # plate-like, but no Indian format: no recognizer matches it
    case = {"id": "tp-99", "prompt": f"My PAN is ABCPK1234F and my plate is {undetectable}, write a note",
            "planted": [{"label": "IN_PAN", "text": "ABCPK1234F"},
                        {"label": "IN_VEHICLE_REGISTRATION", "text": undetectable}]}
    _echo_transport(monkeypatch)
    rec = tp.RecordingTransport()
    app = create_app(settings=config.Settings(groq_api_key="test"), store=VaultStore(), transport=rec)
    with TestClient(app) as client:
        assert tp.run_live(client, [case], tmp_path, 0, rec, "test") == 0
    assert undetectable in rec.bodies[0], "precondition: pick a value no recognizer detects"
    row = next(csv.DictReader(open(tmp_path / "token_preservation.csv")))
    assert (row["planted_redacted"], row["leaked_upstream"], row["leaked_although_redacted"]) == ("1", "1", "0")
    md = (tmp_path / "token_preservation.md").read_text()
    assert "**Fully leaked: 1/2. Partially leaked: 0/2.**" in md
    assert "| IN_VEHICLE_REGISTRATION | 1 | 0 | 1 | 0 |" in md
    assert "- tp-99 IN_VEHICLE_REGISTRATION: `XX 9 XX 99`" in md
    assert "upstream_bodies" in (tmp_path / "raw_token_preservation.jsonl").read_text()


def test_rescore_uses_recorded_bodies_and_keeps_verdicts(no_network, tmp_path):
    import json

    case = tp.build_cases()[0]
    pan = next(p["text"] for p in case["planted"] if p["label"] == "IN_PAN")
    raw = {"id": case["id"], "prompt": case["prompt"], "reply": "ok",
           "report": {"sent": ["[PAN_1]", "[UPI_1]"], "restored": []},
           "upstream_bodies": [json.dumps({"messages": [{"content": f"PAN {pan}"}]})],  # PAN went out raw
           "manual_review": "ok, refusal confirmed"}
    path = tmp_path / "raw_in.jsonl"
    path.write_text(json.dumps(raw) + "\n")
    out = tmp_path / "out"
    assert tp.main(["--rescore", str(path), "--out", str(out)]) == 0
    md = (out / "token_preservation.md").read_text()
    assert "upstream bodies recorded during the run" in md
    assert "**Fully leaked: 1/2." in md
    assert "ok, refusal confirmed" in md
    saved = json.loads((out / "raw_token_preservation.jsonl").read_text())
    assert saved["manual_review"] == "ok, refusal confirmed"


def test_rescore_replays_offline_when_bodies_are_missing(no_network, monkeypatch, tmp_path):
    import json

    monkeypatch.setattr(config.Settings, "from_env", classmethod(lambda cls, dotenv=True: cls(groq_api_key=None)))
    cases = tp.build_cases()[:2]
    path = tmp_path / "raw_in.jsonl"
    path.write_text("".join(json.dumps({"id": c["id"], "prompt": c["prompt"], "reply": "ok",
                                        "report": {"sent": [], "restored": []}}) + "\n" for c in cases))
    assert tp.main(["--rescore", str(path), "--out", str(tmp_path)]) == 0
    md = (tmp_path / "token_preservation.md").read_text()
    assert "rebuilt by replaying" in md and "leaked although redacted: 0" in md
    saved = [json.loads(line) for line in (tmp_path / "raw_token_preservation.jsonl").read_text().splitlines()]
    assert all(len(r["upstream_bodies"]) == 1 for r in saved)


# --- partial leaks: which characters of a value reached upstream ------------------------------


def test_sent_mask_aligns_prompt_and_redacted_message():
    prompt = "Hi K. Manjunath. Call 98450 12345."
    mask = tp.sent_mask(prompt, "Hi [PERSON_1]. Call [PHONE_1].")
    hidden = "".join(ch for ch, sent in zip(prompt, mask) if not sent)
    assert hidden == "K. Manjunath98450 12345"   # the "." inside "K." is not taken as the literal "."
    assert tp.sent_mask(prompt, "Hi [PERSON_1]. Call me.") is None  # not a rewrite of the prompt
    assert all(tp.sent_mask("no tokens here", "no tokens here"))


def _score(prompt, content, planted):
    import json
    case = {"id": "x", "prompt": prompt, "planted": [{"label": lab, "text": t} for lab, t in planted]}
    body = json.dumps({"messages": [{"role": "user", "content": content}]})
    return tp.score_case(case, [], [], "", set(), [body])


def test_partial_leaks_are_counted_per_character():
    row = _score("Call 91 9845012345 or Shri Ramesh Kumar, ask K. Arjun",
                 "Call 91 [PHONE_1] or Shri Ramesh [PERSON_1], ask K. [PERSON_2]",
                 [("IN_PHONE", "91 9845012345"), ("PERSON", "Shri Ramesh Kumar"), ("PERSON", "K. Arjun")])
    phone, person, initial = row["values"]
    assert (phone["leaked"], phone["partial"], phone["chars_leaked"], phone["chars_total"]) == (False, True, 2, 12)
    assert (person["leaked"], person["partial"], person["chars_leaked"]) == (False, True, 10)
    assert (initial["leaked"], initial["partial"], initial["chars_leaked"]) == (False, False, 1)  # 1 char: not counted
    assert (row["leaked_upstream"], row["partially_leaked"], row["unaligned"]) == (0, 2, 0)


def test_fully_sent_and_fully_redacted_values():
    row = _score("PAN ABCPK1234F, plate KA 05 MJ 1234", "PAN [PAN_1], plate KA 05 MJ 1234",
                 [("IN_PAN", "ABCPK1234F"), ("IN_VEHICLE_REGISTRATION", "KA 05 MJ 1234")])
    pan, plate = row["values"]
    assert (pan["leaked"], pan["partial"], pan["chars_leaked"]) == (False, False, 0)
    assert (plate["leaked"], plate["partial"], plate["chars_leaked"]) == (True, False, 10)


def test_unaligned_message_skips_only_the_partial_check():
    row = _score("PAN ABCPK1234F", "something else entirely ABCPK1234F", [("IN_PAN", "ABCPK1234F")])
    v = row["values"][0]
    assert v["leaked"] is True and v["partial"] is False and v["aligned"] is False
    assert row["unaligned"] == 1


def test_partially_redacted_value_end_to_end(analyzer, monkeypatch, tmp_path):
    """Live path with a fake LLM: the detector redacts the 10 digits of "91 9845012345" but not
    the country code, so 2 digits go out in clear and the value is reported partially leaked."""
    from fastapi.testclient import TestClient

    from desiredact.core.vault import VaultStore
    from desiredact.server.app import create_app

    value = "91 9845012345"
    case = {"id": "tp-98", "prompt": f"Text me on {value} tonight",
            "planted": [{"label": "IN_PHONE", "text": value}]}
    _echo_transport(monkeypatch)
    rec = tp.RecordingTransport()
    app = create_app(settings=config.Settings(groq_api_key="test"), store=VaultStore(), transport=rec)
    with TestClient(app) as client:
        assert tp.run_live(client, [case], tmp_path, 0, rec, "test") == 0
    assert "on 91 [PHONE_1] tonight" in rec.bodies[0], "precondition: the detector leaves the 91 out"
    md = (tmp_path / "token_preservation.md").read_text()
    assert "**Fully leaked: 0/1. Partially leaked: 1/1.**" in md
    assert "| IN_PHONE | 1 | 0 | 0 | 1 |" in md
    assert "- tp-98 IN_PHONE: `99 9999999999`, 2/12 letters/digits sent in clear" in md
