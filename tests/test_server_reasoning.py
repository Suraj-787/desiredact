"""REASONING_MODE (drop | restore | keep) for reasoning models such as Groq's gpt-oss.
Groq mocked; all values synthetic."""

import httpx
import pytest
from fastapi.testclient import TestClient

from desiredact.server.config import Settings

from .server_fakes import FakeGroq, completion, make_app

GPT_OSS = "openai/gpt-oss-120b"
PROMPT = "My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request"
REASONING = "The user gave PAN [PAN_1] and UPI [UPI_1]; keep both placeholders verbatim."
CONTENT = "Refund for PAN [PAN_1] to [UPI_1]."


def chat(client, **extra):
    return client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": PROMPT}], **extra},
        headers={"X-Session-Id": "s1"},
    )


def app_with(mode, model=GPT_OSS, reply=None):
    fake = FakeGroq(reply or (lambda body: httpx.Response(200, json=completion(CONTENT, reasoning=REASONING))))
    return fake, TestClient(make_app(fake, model=model, reasoning_mode=mode))


# --- settings ----------------------------------------------------------------------

def test_default_mode_is_drop(monkeypatch):
    monkeypatch.delenv("REASONING_MODE", raising=False)
    assert Settings.from_env(dotenv=False).reasoning_mode == "drop"
    assert Settings().reasoning_mode == "drop"


@pytest.mark.parametrize("raw, mode", [("restore", "restore"), (" KEEP ", "keep"), ("Drop", "drop")])
def test_mode_from_env(monkeypatch, raw, mode):
    monkeypatch.setenv("REASONING_MODE", raw)
    assert Settings.from_env(dotenv=False).reasoning_mode == mode


def test_invalid_mode_rejected(monkeypatch):
    monkeypatch.setenv("REASONING_MODE", "show")
    with pytest.raises(ValueError, match="REASONING_MODE must be one of drop, restore, keep"):
        Settings.from_env(dotenv=False)


# --- request side ----------------------------------------------------------------------

def test_drop_asks_gpt_oss_not_to_reason_aloud(analyzer):
    fake, client = app_with("drop")
    chat(client, include_reasoning=True, reasoning_format="parsed", reasoning_effort="low")
    assert fake.last["include_reasoning"] is False
    assert "reasoning_format" not in fake.last  # mutually exclusive with include_reasoning on Groq
    assert fake.last["reasoning_effort"] == "low"  # other reasoning settings untouched


def test_drop_leaves_other_models_request_alone(analyzer):
    fake, client = app_with("drop", model="qwen/qwen3-32b")
    chat(client, reasoning_format="parsed")
    assert "include_reasoning" not in fake.last
    assert fake.last["reasoning_format"] == "parsed"


@pytest.mark.parametrize("mode", ["restore", "keep"])
def test_restore_and_keep_pass_client_params_through(analyzer, mode):
    fake, client = app_with(mode)
    chat(client)
    assert "include_reasoning" not in fake.last
    chat(client, include_reasoning=True)
    assert fake.last["include_reasoning"] is True


def test_reasoning_in_history_is_redacted(analyzer):
    fake, client = app_with("restore")
    history = [
        {"role": "user", "content": PROMPT},
        {"role": "assistant", "content": "Done.", "reasoning": "User's PAN is ABCPK1234F."},
        {"role": "user", "content": "thanks"},
    ]
    client.post("/v1/chat/completions", json={"messages": history}, headers={"X-Session-Id": "s1"})
    assert fake.last["messages"][1]["reasoning"] == "User's PAN is [PAN_1]."
    assert "ABCPK1234F" not in fake.sent_text()


# --- response side (non-streaming) -------------------------------------------------------

def test_drop_removes_reasoning(analyzer):
    _, client = app_with("drop")  # upstream ignores include_reasoning=false and sends it anyway
    message = chat(client).json()["choices"][0]["message"]
    assert message == {"role": "assistant", "content": "Refund for PAN ABCPK1234F to ritvik@okhdfcbank."}


def test_restore_restores_reasoning(analyzer):
    _, client = app_with("restore")
    r = chat(client)
    message = r.json()["choices"][0]["message"]
    assert message["reasoning"] == "The user gave PAN ABCPK1234F and UPI ritvik@okhdfcbank; keep both placeholders verbatim."
    assert message["content"] == "Refund for PAN ABCPK1234F to ritvik@okhdfcbank."
    assert r.json()["desiredact"]["restored"] == ["[PAN_1]", "[UPI_1]"]


def test_keep_passes_reasoning_unchanged(analyzer):
    _, client = app_with("keep")
    message = chat(client).json()["choices"][0]["message"]
    assert message["reasoning"] == REASONING
    assert message["content"] == "Refund for PAN ABCPK1234F to ritvik@okhdfcbank."


def test_report_counts_content_only(analyzer):
    reply = lambda body: httpx.Response(200, json=completion("Refund to [UPI_1].", reasoning="PAN is [PAN_1], [PAN_9]"))
    _, client = app_with("restore", reply=reply)
    report = chat(client).json()["desiredact"]
    assert report["restored"] == ["[UPI_1]"]
    assert report["missing"] == ["[PAN_1]"]
    assert report["unknown"] == []


@pytest.mark.parametrize("mode, expected", [
    ("drop", None),
    ("restore", "PAN ABCPK1234F"),
    ("keep", "PAN [PAN_1]"),
])
def test_reasoning_content_field_too(analyzer, mode, expected):
    data = completion(CONTENT)
    data["choices"][0]["message"]["reasoning_content"] = "PAN [PAN_1]"
    _, client = app_with(mode, reply=lambda body: httpx.Response(200, json=data))
    assert chat(client).json()["choices"][0]["message"].get("reasoning_content") == expected


# --- streaming ----------------------------------------------------------------------------

import json  # noqa: E402

from .server_fakes import sse_bytes  # noqa: E402

RESTORED_REASONING = "The user gave PAN ABCPK1234F and UPI ritvik@okhdfcbank; keep both placeholders verbatim."
RESTORED_CONTENT = "Refund for PAN ABCPK1234F to ritvik@okhdfcbank."


def chunk(delta, finish=None, index=0):
    return {"id": "chatcmpl-test", "object": "chat.completion.chunk", "created": 1765000000, "model": GPT_OSS,
            "choices": [{"index": index, "delta": delta, "finish_reason": finish}]}


def stream_reply(chunks):
    return lambda body: httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse_bytes(chunks))


def reasoning_then_content(reasoning_pieces, content_pieces):
    return (
        [chunk({"role": "assistant", "content": ""})]
        + [chunk({"reasoning": p}) for p in reasoning_pieces]
        + [chunk({"content": p}) for p in content_pieces]
        + [chunk({}, finish="stop")]
    )


def parse(resp):
    events = [e[len("data: "):] for e in resp.text.split("\n\n") if e.startswith("data: ")]
    assert events[-1] == "[DONE]"
    chunks = [json.loads(e) for e in events[:-1]]
    text = {"content": "", "reasoning": ""}
    for c in chunks:
        for ch in c.get("choices", []):
            for key in text:
                text[key] += ch["delta"].get(key) or ""
    return text, chunks


def stream_chat(mode, chunks):
    _, client = app_with(mode, reply=stream_reply(chunks))
    return parse(chat(client, stream=True))


def test_stream_drop(analyzer):
    chunks = reasoning_then_content([REASONING[:20], REASONING[20:]], [CONTENT[:15], CONTENT[15:]])
    text, out = stream_chat("drop", chunks)
    assert text == {"content": RESTORED_CONTENT, "reasoning": ""}
    assert not any("reasoning" in ch["delta"] for c in out for ch in c.get("choices", []))
    # the two reasoning-only chunks are not forwarded as empty deltas
    assert len(out) == len(chunks) - 2 + 1  # + report chunk


def test_stream_restore_split_at_every_position(analyzer):
    fake, client = app_with("restore")
    for i in range(len(REASONING) + 1):
        fake.reply = stream_reply(reasoning_then_content([REASONING[:i], REASONING[i:]], [CONTENT]))
        text, _ = parse(chat(client, stream=True))
        assert text == {"content": RESTORED_CONTENT, "reasoning": RESTORED_REASONING}, f"split at {i}"


def test_stream_restore_interleaved_with_content(analyzer):
    # a token split in the reasoning must not be glued to content arriving in between
    chunks = [
        chunk({"role": "assistant", "reasoning": "PAN is [PA"}),
        chunk({"content": "Refund for [UP"}),
        chunk({"reasoning": "N_1]"}),
        chunk({"content": "I_1]."}),
        chunk({}, finish="stop"),
    ]
    text, _ = stream_chat("restore", chunks)
    assert text == {"content": "Refund for ritvik@okhdfcbank.", "reasoning": "PAN is ABCPK1234F"}


def test_stream_restore_flushes_held_reasoning_at_finish(analyzer):
    chunks = [chunk({"reasoning": "the PAN token is PAN_1"}), chunk({"content": "ok"}), chunk({}, finish="stop")]
    text, out = stream_chat("restore", chunks)
    assert text["reasoning"] == "the PAN token is ABCPK1234F"
    finish = [c for c in out if c.get("choices") and c["choices"][0]["finish_reason"] == "stop"][0]
    assert finish["choices"][0]["delta"]["reasoning"] == "ABCPK1234F"


def test_stream_restore_flushes_reasoning_when_stream_breaks_off(analyzer):
    chunks = [chunk({"reasoning": "PAN_1"})]  # no finish_reason, no content
    text, _ = stream_chat("restore", chunks)
    assert text == {"content": "", "reasoning": "ABCPK1234F"}


def test_stream_keep(analyzer):
    chunks = reasoning_then_content([REASONING[:20], REASONING[20:]], [CONTENT])
    text, _ = stream_chat("keep", chunks)
    assert text == {"content": RESTORED_CONTENT, "reasoning": REASONING}


def test_stream_report_counts_content_only(analyzer):
    chunks = reasoning_then_content(["[PAN_1] [PAN_9]"], ["[UPI_1]"])
    _, out = stream_chat("restore", chunks)
    report = out[-1]["desiredact"]
    assert (report["restored"], report["missing"], report["unknown"]) == (["[UPI_1]"], ["[PAN_1]"], [])
