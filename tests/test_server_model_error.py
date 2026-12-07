"""An unknown GROQ_MODEL gives a message that says to set GROQ_MODEL. Groq mocked."""

import httpx
import pytest
from fastapi.testclient import TestClient

from .server_fakes import FakeGroq, make_app

# What Groq returns for a model id it does not know (OpenAI-compatible shape).
GROQ_404 = {"error": {"message": "The model `llama-9-mega` does not exist or you do not have access to it.",
                      "type": "invalid_request_error", "code": "model_not_found"}}


def chat(client, stream=False):
    return client.post("/v1/chat/completions", json={"stream": stream, "messages": [{"role": "user", "content": "hi"}]},
                       headers={"X-Session-Id": "s1"})


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    "status, body",
    [
        (404, GROQ_404),
        (404, {"error": {"message": "The model `llama-9-mega` does not exist or you do not have access to it.",
                         "type": "invalid_request_error"}}),  # no code: matched on the message
        (400, {"error": {"message": "The model `llama-9-mega` has been decommissioned and is no longer supported.",
                         "type": "invalid_request_error", "code": "model_decommissioned"}}),
        (400, {"error": {"message": "model not found: llama-9-mega", "type": "invalid_request_error"}}),
    ],
)
def test_model_not_found(analyzer, status, body, stream):
    fake = FakeGroq(httpx.Response(status, json=body))
    client = TestClient(make_app(fake, model="llama-9-mega"))
    r = chat(client, stream)
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "model_not_found"
    assert err["type"] == "invalid_request_error"
    assert "'llama-9-mega'" in err["message"]
    assert "Set GROQ_MODEL in .env" in err["message"]
    assert "openai/gpt-oss-120b" in err["message"]
    assert r.headers["X-Session-Id"] == "s1"


@pytest.mark.parametrize(
    "status, body",
    [
        (404, {"error": {"message": "Unknown request URL: POST /openai/v1/chat/complet", "type": "invalid_request_error",
                         "code": "unknown_url"}}),
        (400, {"error": {"message": "messages[0].content is required", "type": "invalid_request_error"}}),
        (400, {"error": {"message": "This model does not support tool use", "type": "invalid_request_error"}}),
        (401, {"error": {"message": "Invalid API Key", "type": "invalid_request_error", "code": "invalid_api_key"}}),
    ],
)
def test_other_errors_still_pass_through(analyzer, status, body):
    client = TestClient(make_app(FakeGroq(httpx.Response(status, json=body))))
    r = chat(client)
    assert r.status_code == status
    assert r.json() == body
