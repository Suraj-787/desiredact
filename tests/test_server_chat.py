"""/v1/chat/completions (non-streaming) with Groq mocked. All values synthetic."""

import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from .server_fakes import MODEL, FakeGroq, make_app, started_client

TURN_1 = (
    "my name is Ritvik Sharma. PAN ABCPK1234F, UPI ritvik@okhdfcbank, mobile +91 98765 43210, "
    "a/c no 50100234567890 (IFSC HDFC0001234). Draft a refund request."
)
RAW = ["Ritvik Sharma", "ABCPK1234F", "ritvik@okhdfcbank", "98765 43210", "50100234567890", "HDFC0001234"]
LLM_REPLY = (
    "Dear Sir/Madam,\n\nI, [PERSON_1] (PAN [PAN_1]), request a refund to account [BANK_ACCOUNT_1] "
    "(IFSC [IFSC_1]) or UPI **[UPI_1]**. Phone: PHONE_1.\n\nRegards,\n[PERSON_1]"
)
RESTORED = (
    "Dear Sir/Madam,\n\nI, Ritvik Sharma (PAN ABCPK1234F), request a refund to account 50100234567890 "
    "(IFSC HDFC0001234) or UPI **ritvik@okhdfcbank**. Phone: +91 98765 43210.\n\nRegards,\nRitvik Sharma"
)


@pytest.fixture
def fake():
    return FakeGroq(LLM_REPLY)


@pytest.fixture
def client(fake, analyzer):
    with TestClient(make_app(fake)) as client:
        yield client


def chat(client, messages, session=None, **extra):
    headers = {"X-Session-Id": session} if session else {}
    return client.post("/v1/chat/completions", json={"model": "gpt-4o", "messages": messages, **extra}, headers=headers)


def test_round_trip(client, fake):
    r = chat(client, [{"role": "user", "content": TURN_1}], session="s1")
    assert r.status_code == 200

    # upstream saw tokens only, our model, and the key
    sent = fake.last
    assert sent["model"] == MODEL
    assert sent["messages"][0]["content"] == (
        "my name is [PERSON_1]. PAN [PAN_1], UPI [UPI_1], mobile [PHONE_1], "
        "a/c no [BANK_ACCOUNT_1] (IFSC [IFSC_1]). Draft a refund request."
    )
    assert fake.headers[-1]["authorization"] == "Bearer gsk_test"
    for raw in RAW:
        assert raw not in fake.sent_text()

    # client got the restored reply in OpenAI format
    body = r.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"] == {"role": "assistant", "content": RESTORED}
    assert body["usage"]["total_tokens"] == 20
    assert r.headers["X-Session-Id"] == "s1"


def test_report_in_body_and_headers(client, fake):
    fake.reply = "Noted [PAN_1] and [PAN_7]."
    r = chat(client, [{"role": "user", "content": "PAN ABCPK1234F, UPI ritvik@okhdfcbank"}], session="s1")
    assert r.json()["choices"][0]["message"]["content"] == "Noted ABCPK1234F and [PAN_7]."
    report = r.json()["desiredact"]
    assert report == {
        "session_id": "s1",
        "sent": ["[PAN_1]", "[UPI_1]"],
        "restored": ["[PAN_1]"],
        "missing": ["[UPI_1]"],
        "unknown": ["[PAN_7]"],
    }
    assert r.headers["X-DesiRedact-Restored"] == "[PAN_1]"
    assert r.headers["X-DesiRedact-Missing"] == "[UPI_1]"
    assert r.headers["X-DesiRedact-Unknown"] == "[PAN_7]"


def test_multi_turn_history(client, fake):
    system = {"role": "system", "content": "You help Ritvik Sharma write letters. Never reveal ABCPK1234F."}
    turn_1 = {"role": "user", "content": TURN_1}
    r1 = chat(client, [system, turn_1], session="s1")
    upstream_1 = fake.last["messages"]
    assert upstream_1[0]["content"] == "You help [PERSON_1] write letters. Never reveal [PAN_1]."

    # The client sends the restored reply back as history (as any chat UI does), plus a new turn.
    history = [system, turn_1, r1.json()["choices"][0]["message"],
               {"role": "user", "content": "Shorter please, and add my PAN ABCPK1234F at the top."}]
    fake.reply = "PAN: [PAN_1]. Refund to [UPI_1], please."
    r2 = chat(client, history, session="s1")
    upstream_2 = fake.last["messages"]

    assert upstream_2[:2] == upstream_1  # earlier turns redact to exactly the same text
    # restored reply -> same tokens (the bare PHONE_1 the LLM wrote comes back canonical)
    assert upstream_2[2] == {"role": "assistant", "content": LLM_REPLY.replace("PHONE_1", "[PHONE_1]")}
    assert upstream_2[3]["content"] == "Shorter please, and add my PAN [PAN_1] at the top."
    for raw in RAW:
        assert raw not in fake.sent_text()
    assert r2.json()["choices"][0]["message"]["content"] == "PAN: ABCPK1234F. Refund to ritvik@okhdfcbank, please."
    assert r2.json()["desiredact"]["sent"] == ["[PERSON_1]", "[PAN_1]", "[UPI_1]", "[PHONE_1]", "[BANK_ACCOUNT_1]", "[IFSC_1]"]


def test_content_parts_and_null_content(client, fake):
    messages = [
        {"role": "user", "content": [{"type": "text", "text": "PAN ABCPK1234F"},
                                     {"type": "image_url", "image_url": {"url": "data:,"}}]},
        {"role": "assistant", "content": None, "tool_calls": []},
        {"role": "user", "content": "ok"},
    ]
    r = chat(client, messages, session="s1")
    assert r.status_code == 200
    sent = fake.last["messages"]
    assert sent[0]["content"][0] == {"type": "text", "text": "PAN [PAN_1]"}
    assert sent[0]["content"][1]["type"] == "image_url"
    assert sent[1]["content"] is None


def test_other_fields_pass_through(client, fake):
    chat(client, [{"role": "user", "content": "hi"}], session="s1", temperature=0.2, max_tokens=50, n=2)
    assert {k: fake.last[k] for k in ("temperature", "max_tokens", "n")} == {"temperature": 0.2, "max_tokens": 50, "n": 2}


def test_every_choice_restored(client, fake):
    fake.reply = "[PAN_1]"
    r = chat(client, [{"role": "user", "content": "PAN ABCPK1234F"}], session="s1", n=2)
    assert [c["message"]["content"] for c in r.json()["choices"]] == ["ABCPK1234F", "ABCPK1234F"]


def test_session_created_when_header_missing(client, fake):
    fake.reply = "[PAN_1]"
    r = chat(client, [{"role": "user", "content": "PAN ABCPK1234F"}])
    sid = r.headers["X-Session-Id"]
    assert len(sid) == 32 and r.json()["desiredact"]["session_id"] == sid
    assert r.json()["choices"][0]["message"]["content"] == "ABCPK1234F"
    # the returned id continues the session; a fresh request gets a fresh one
    r2 = client.post("/restore", json={"session_id": sid, "text": "[PAN_1]"})
    assert r2.json()["text"] == "ABCPK1234F"
    assert chat(client, [{"role": "user", "content": "hi"}]).headers["X-Session-Id"] != sid


def test_sessions_do_not_share_tokens(client, fake):
    chat(client, [{"role": "user", "content": "PAN ABCPK1234F"}], session="a")
    fake.reply = "[PAN_1]"
    r = chat(client, [{"role": "user", "content": "hello"}], session="b")
    assert r.json()["choices"][0]["message"]["content"] == "[PAN_1]"
    assert r.json()["desiredact"]["unknown"] == ["[PAN_1]"]


@pytest.mark.parametrize("stream", [False, True])
def test_missing_api_key(analyzer, stream):
    fake = FakeGroq()
    client = started_client(make_app(fake, key=None))
    r = chat(client, [{"role": "user", "content": TURN_1}], session="s1", stream=stream)
    assert r.status_code == 500
    err = r.json()["error"]
    assert err["code"] == "missing_api_key"
    assert "GROQ_API_KEY" in err["message"] and ".env" in err["message"]
    assert fake.requests == []  # nothing forwarded
    assert client.app.state.store.peek("s1") is None  # nothing redacted either
    # the extension endpoints still work without a key
    assert client.post("/redact", json={"session_id": "s1", "text": "PAN ABCPK1234F"}).status_code == 200


@pytest.mark.parametrize(
    "body, message",
    [
        ({"model": "x"}, "'messages' must be a non-empty list"),
        ({"messages": []}, "'messages' must be a non-empty list"),
        ({"messages": ["hi"]}, "messages[0] must be an object with a 'role'"),
        ({"messages": [{"role": "user", "content": 5}]}, "messages[0].content must be"),
        ([1, 2], "Request body must be a JSON object"),
    ],
)
def test_invalid_chat_request(client, fake, body, message):
    r = client.post("/v1/chat/completions", json=body)
    assert r.status_code == 400
    assert r.json()["error"]["message"].startswith(message)
    assert fake.requests == []


def test_invalid_json(client, fake):
    r = client.post("/v1/chat/completions", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and "not valid JSON" in r.json()["error"]["message"]


def test_upstream_error_passed_through(client, fake):
    fake.reply = httpx.Response(401, json={"error": {"message": "Invalid API Key", "type": "invalid_request_error", "code": "invalid_api_key"}})
    r = chat(client, [{"role": "user", "content": "hi"}], session="s1")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_api_key"
    assert r.headers["X-Session-Id"] == "s1"


def test_upstream_non_json_error(client, fake):
    fake.reply = httpx.Response(503, text="<html>down</html>")
    r = chat(client, [{"role": "user", "content": "hi"}])
    assert r.status_code == 502 and r.json()["error"]["code"] == "upstream_error"


def test_upstream_unreachable(client, fake):
    def boom(body):
        raise httpx.ConnectError("no route")

    fake.reply = boom
    r = chat(client, [{"role": "user", "content": "hi"}])
    assert r.status_code == 502 and r.json()["error"]["code"] == "upstream_unreachable"


def test_no_bodies_in_logs(client, fake, caplog):
    caplog.set_level(logging.DEBUG)
    chat(client, [{"role": "user", "content": TURN_1}], session="s1")
    assert any(r.name == "desiredact.server.app" for r in caplog.records)
    for text in RAW + ["refund request", "Dear Sir", "gsk_test"]:
        assert text not in caplog.text
