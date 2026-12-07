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
