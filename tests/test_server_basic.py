"""Server: /health, /redact, /restore, CORS, no bodies in logs. All values synthetic."""

import logging

import pytest
from fastapi.testclient import TestClient

from desiredact.server.app import create_app
from desiredact.server.config import DEFAULT_MODEL, Settings
from desiredact.core.vault import TOKEN_LABELS, VaultStore

TEXT = "My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request"
CLEAN = "My PAN is [PAN_1] and UPI is [UPI_1], draft a refund request"
EXTENSION = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"


@pytest.fixture
def client(analyzer):
    app = create_app(Settings(groq_api_key=None), store=VaultStore())
    with TestClient(app) as client:
        yield client


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    labels = body.pop("token_labels")
    assert body == {"status": "ok", "model": DEFAULT_MODEL, "api_key_configured": False, "sessions": 0}
    # the extension keeps only these labels in "taken" (the server rejects others)
    assert labels == sorted(set(TOKEN_LABELS.values())) and "PAN" in labels and "BANK_ACCOUNT" in labels


def test_redact(client):
    r = client.post("/redact", json={"session_id": "s1", "text": TEXT})
    assert r.status_code == 200
    body = r.json()
    assert body["text"] == CLEAN
    assert body["tokens"] == ["[PAN_1]", "[UPI_1]"]
    assert [(e["entity_type"], e["token"]) for e in body["entities"]] == [("IN_PAN", "[PAN_1]"), ("UPI_ID", "[UPI_1]")]
    for e in body["entities"]:
        assert body["text"][e["clean_start"] : e["clean_end"]] == e["token"]
        assert "value" not in e
    assert "ABCPK1234F" not in r.text


def test_redact_entity_filter_and_allow_list(client):
    r = client.post("/redact", json={"session_id": "s1", "text": TEXT, "entities": ["IN_PAN"]})
    assert r.json()["text"] == "My PAN is [PAN_1] and UPI is ritvik@okhdfcbank, draft a refund request"
    r = client.post("/redact", json={"session_id": "s1", "text": TEXT, "entities": ["LOCATION"]})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_entities"


def test_restore_with_report(client):
    client.post("/redact", json={"session_id": "s1", "text": TEXT})
    r = client.post("/restore", json={"session_id": "s1", "text": "Refund to PAN_1 holder, [ref [FOO_1]]"})
    assert r.status_code == 200
    body = r.json()
    assert body["text"] == "Refund to ABCPK1234F holder, [ref [FOO_1]]"
    assert (body["restored"], body["missing"], body["unknown"]) == (["[PAN_1]"], ["[UPI_1]"], ["[FOO_1]"])
    assert r.headers["X-DesiRedact-Restored"] == "[PAN_1]"
    assert r.headers["X-DesiRedact-Missing"] == "[UPI_1]"
    assert r.headers["X-DesiRedact-Unknown"] == "[FOO_1]"


def test_restore_expected(client):
    client.post("/redact", json={"session_id": "s1", "text": TEXT})
    r = client.post("/restore", json={"session_id": "s1", "text": "[UPI_1]", "expected": ["[UPI_1]"]})
    assert r.json()["missing"] == [] and r.headers["X-DesiRedact-Missing"] == ""


def test_sessions_are_separate(client):
    client.post("/redact", json={"session_id": "s1", "text": TEXT})
    r = client.post("/restore", json={"session_id": "s2", "text": "[PAN_1]"})
    assert r.json()["text"] == "[PAN_1]"
    assert r.json()["unknown"] == ["[PAN_1]"]


@pytest.mark.parametrize(
    "payload",
    [
        {"text": "x"},  # no session id
        {"session_id": "", "text": "x"},
        {"session_id": "s" * 257, "text": "x"},
        {"session_id": "s1"},  # no text
    ],
)
def test_invalid_requests(client, payload):
    for path in ("/redact", "/restore"):
        r = client.post(path, json=payload)
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "invalid_request"


def test_validation_error_does_not_echo_input(client):
    r = client.post("/redact", json={"session_id": "s1", "text": 9876543210})
    assert r.status_code == 422
    assert "9876543210" not in r.text


@pytest.mark.parametrize(
    "origin, allowed",
    [
        (EXTENSION, True),
        ("http://localhost:3000", True),
        ("http://127.0.0.1:8000", True),
        ("https://localhost", True),
        ("https://chatgpt.com", False),
        ("https://claude.ai", False),
        ("http://localhost.evil.com", False),
        ("chrome-extension://short", False),
        ("moz-extension://abcdefghijklmnopabcdefghijklmnop", False),
    ],
)
def test_cors(client, origin, allowed):
    r = client.options(
        "/redact",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"},
    )
    assert (r.headers.get("access-control-allow-origin") == origin) is allowed
    r = client.post("/redact", json={"session_id": "s1", "text": "hi"}, headers={"Origin": origin})
    assert (r.headers.get("access-control-allow-origin") == origin) is allowed


def test_cors_exposes_report_headers(client):
    r = client.post("/restore", json={"session_id": "s1", "text": "x"}, headers={"Origin": EXTENSION})
    exposed = r.headers["access-control-expose-headers"].lower()
    for h in ("x-session-id", "x-desiredact-restored", "x-desiredact-missing", "x-desiredact-unknown"):
        assert h in exposed


def test_no_bodies_in_logs(client, caplog):
    caplog.set_level(logging.DEBUG)
    client.post("/redact", json={"session_id": "s1", "text": TEXT})
    client.post("/restore", json={"session_id": "s1", "text": CLEAN})
    assert caplog.records  # something was logged ...
    for raw in ("ABCPK1234F", "ritvik@okhdfcbank", "refund request"):
        assert raw not in caplog.text  # ... but no values and no text


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "  ")
    monkeypatch.setenv("GROQ_MODEL", "some-model")
    monkeypatch.setenv("GROQ_BASE_URL", "http://localhost:9999/v1/")
    s = Settings.from_env(dotenv=False)
    assert s.groq_api_key is None
    assert s.groq_model == "some-model"
    assert s.groq_base_url == "http://localhost:9999/v1"
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secret")
    assert "gsk_secret" not in repr(Settings.from_env(dotenv=False))


def test_default_model_matches_env_example():
    import re
    from pathlib import Path

    example = Path(__file__).resolve().parents[1] / ".env.example"
    model = re.search(r"^GROQ_MODEL=(.*)$", example.read_text(), re.M).group(1).strip()
    assert model == DEFAULT_MODEL == "openai/gpt-oss-120b"
