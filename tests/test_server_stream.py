"""/v1/chat/completions with stream: true, Groq mocked. All values synthetic."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from .server_fakes import FakeGroq, make_app, sse_bytes, sse_chunks

PROMPT = "My PAN is ABCPK1234F, UPI ritvik@okhdfcbank, phone +91 98765 43210. Draft a refund request."
REPLY = "Refund for PAN [PAN_1] to [UPI_1]; call PHONE_1."
RESTORED = "Refund for PAN ABCPK1234F to ritvik@okhdfcbank; call +91 98765 43210."
SENT = ["[PAN_1]", "[UPI_1]", "[PHONE_1]"]


def streamed(*chunk_lists, done=True, split_bytes=None):
    """Upstream reply: SSE events of the given chunks, optionally cut into arbitrary byte pieces."""
    body = sse_bytes([c for chunks in chunk_lists for c in chunks], done=done)

    def reply(request_body):
        assert request_body["stream"] is True
        if split_bytes is None:
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body)

        async def pieces():
            for a, b in zip([0] + split_bytes, split_bytes + [len(body)]):
                yield body[a:b]

        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=pieces())

    return reply


def parse(resp):
    """-> (content per choice index, report, saw [DONE], all chunks)."""
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = [line[len("data: "):] for line in resp.text.split("\n\n") if line.startswith("data: ")]
    assert events[-1] == "[DONE]"
    chunks = [json.loads(e) for e in events[:-1]]
    content = {}
    for c in chunks:
        for ch in c.get("choices", []):
            content[ch["index"]] = content.get(ch["index"], "") + (ch.get("delta", {}).get("content") or "")
    reports = [c["desiredact"] for c in chunks if "desiredact" in c]
    assert len(reports) == 1 and chunks[-1].get("desiredact") == reports[0]  # report is the last chunk
    assert chunks[-1]["choices"] == []
    return content, reports[0], chunks


@pytest.fixture
def fake():
    return FakeGroq()


@pytest.fixture
def client(fake, analyzer):
    with TestClient(make_app(fake)) as client:
        yield client


def chat(client, session="s1", **extra):
    return client.post(
        "/v1/chat/completions",
        json={"model": "x", "stream": True, "messages": [{"role": "user", "content": PROMPT}], **extra},
        headers={"X-Session-Id": session},
    )


def test_stream_round_trip(client, fake):
    fake.reply = streamed(sse_chunks(["Refund for PAN [PAN", "_1] to [UPI_1]; ", "call PHONE_1."]))
    r = chat(client)
    assert r.status_code == 200
    assert r.headers["X-Session-Id"] == "s1"
    for raw in ("ABCPK1234F", "ritvik@okhdfcbank", "98765 43210"):
        assert raw not in fake.sent_text()
    content, report, chunks = parse(r)
    assert content == {0: RESTORED}
    assert report == {"session_id": "s1", "sent": SENT, "restored": SENT, "missing": [], "unknown": []}
    assert chunks[0]["choices"][0]["delta"]["role"] == "assistant"
    assert all(c["id"] == "chatcmpl-test" and c["object"] == "chat.completion.chunk" for c in chunks)


def test_token_split_at_every_position(client, fake):
    chat(client)  # create the session's tokens once
    for i in range(len(REPLY) + 1):
        fake.reply = streamed(sse_chunks([REPLY[:i], REPLY[i:]]))
        content, report, _ = parse(chat(client))
        assert content == {0: RESTORED}, f"split at {i}: {REPLY[:i]!r} | {REPLY[i:]!r}"
        assert report["restored"] == SENT and report["unknown"] == []


def test_one_char_per_chunk(client, fake):
    fake.reply = streamed(sse_chunks(list(REPLY)))
    content, _, chunks = parse(chat(client))
    assert content == {0: RESTORED}
    # no chunk ever shows part of a token
    for c in chunks:
        for ch in c.get("choices", []):
            piece = ch.get("delta", {}).get("content") or ""
            assert "[" not in piece and "PAN_" not in piece and "_1" not in piece


def test_sse_bytes_split_anywhere(client, fake):
    body_len = len(sse_bytes(sse_chunks(["Refund for PAN [PAN", "_1] to [UPI_1]; call PHONE_1."])))
    for step in (1, 7, 31):
        fake.reply = streamed(
            sse_chunks(["Refund for PAN [PAN", "_1] to [UPI_1]; call PHONE_1."]),
            split_bytes=list(range(step, body_len, step)),
        )
        content, _, _ = parse(chat(client))
        assert content == {0: RESTORED}


def test_held_token_flushed_into_finish_chunk(client, fake):
    fake.reply = streamed(sse_chunks(["call ", "PHONE_1"]))
    _, _, chunks = parse(chat(client))
    finish = [c for c in chunks if c["choices"] and c["choices"][0].get("finish_reason") == "stop"]
    assert finish[0]["choices"][0]["delta"]["content"] == "+91 98765 43210"


def test_buffer_flushed_when_stream_ends_without_finish_or_done(client, fake):
    fake.reply = streamed(sse_chunks(["call ", "PHONE_1"], finish=False), done=False)
    content, report, chunks = parse(chat(client))
    assert content == {0: "call +91 98765 43210"}
    assert chunks[-2]["choices"] == [{"index": 0, "delta": {"content": "+91 98765 43210"}, "finish_reason": None}]
    assert report["restored"] == ["[PHONE_1]"]


def test_unfinished_token_flushed_as_is(client, fake):
    fake.reply = streamed(sse_chunks(["see [PAN_1] and [PA"]))
    content, report, _ = parse(chat(client))
    assert content == {0: "see ABCPK1234F and [PA"}
    assert report["missing"] == ["[UPI_1]", "[PHONE_1]"]


def test_interleaved_choices(client, fake):
    a, b = sse_chunks(["A: [PA", "N_1]"], index=0), sse_chunks(["B: [UP", "I_1]"], index=1)
    fake.reply = streamed([x for pair in zip(a, b) for x in pair])
    content, report, _ = parse(chat(client, n=2))
    assert content == {0: "A: ABCPK1234F", 1: "B: ritvik@okhdfcbank"}
    assert report["restored"] == ["[PAN_1]", "[UPI_1]"]
    assert report["missing"] == ["[PHONE_1]"]


def test_unknown_token_reported(client, fake):
    fake.reply = streamed(sse_chunks(["[PAN_1] and [PAN_", "4]"]))
    content, report, _ = parse(chat(client))
    assert content == {0: "ABCPK1234F and [PAN_4]"}
    assert report["unknown"] == ["[PAN_4]"]


def test_usage_and_extra_chunks_pass_through(client, fake):
    usage = {"id": "chatcmpl-test", "object": "chat.completion.chunk", "choices": [],
             "x_groq": {"usage": {"total_tokens": 9}}}
    fake.reply = streamed(sse_chunks(["[PAN_1]"]), [usage])
    _, _, chunks = parse(chat(client))
    assert any(c.get("x_groq") == {"usage": {"total_tokens": 9}} for c in chunks)


def test_upstream_error_before_stream(client, fake):
    fake.reply = httpx.Response(429, json={"error": {"message": "Rate limit", "type": "rate_limit", "code": "rate_limit_exceeded"}})
    r = chat(client)
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "rate_limit_exceeded"


def test_upstream_breaks_mid_stream(client, fake):
    body = sse_bytes(sse_chunks(["Hi [PAN_1], call PHONE_1"], finish=False), done=False)

    def reply(request_body):
        async def pieces():
            yield body
            raise httpx.ReadError("connection reset")

        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=pieces())

    fake.reply = reply
    r = chat(client)
    assert r.status_code == 200
    content, report, chunks = parse(r)
    assert content == {0: "Hi ABCPK1234F, call +91 98765 43210"}  # held tail still flushed
    assert any(c.get("error", {}).get("code") == "upstream_stream_error" for c in chunks)


def test_session_created_when_header_missing_stream(client, fake):
    fake.reply = streamed(sse_chunks(["[PAN_1]"]))
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": [{"role": "user", "content": PROMPT}]})
    sid = r.headers["X-Session-Id"]
    content, report, _ = parse(r)
    assert content == {0: "ABCPK1234F"} and report["session_id"] == sid


def test_no_bodies_in_logs_stream(client, fake, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    fake.reply = streamed(sse_chunks(list(REPLY)))
    parse(chat(client))
    assert any("chat (stream)" in r.getMessage() for r in caplog.records)
    for text in ("ABCPK1234F", "ritvik@okhdfcbank", "98765 43210", "Draft a refund", "Refund for", "gsk_test"):
        assert text not in caplog.text
