"""DesiRedact local server.

* ``GET  /health``    liveness, configured model, whether an API key is set, token labels.
* ``POST /redact``    ``{session_id, text, entities?, taken?}`` -> clean text + entity records
  (extension). ``taken`` = {token label: highest number already used}; new tokens go above it.
* ``POST /restore``   ``{session_id, text, expected?}`` -> text with real values + restore report.
* ``POST /v1/chat/completions``  OpenAI-compatible gateway: redact all messages, forward to the
  upstream LLM (Groq; key and model from ``.env``), restore the reply. The session id comes from
  the ``X-Session-Id`` header; without one a new session is created. The id is always returned
  in the ``X-Session-Id`` response header. ``stream: true`` is supported (see ``gateway.py``).

Run: ``uvicorn desiredact.server.app:app --port 8000``.

Privacy rules: request and response bodies are never logged (entity types, counts and token
names only); the vault is the in-memory ``VaultStore``. CORS admits only Chrome extensions and
localhost pages.

Restore report: every response that restores text carries the token names it restored, the
expected tokens that never appeared (missing) and token-shaped text the session does not know
(unknown), in the ``X-DesiRedact-*`` headers and in the JSON body. Token names hold no PII.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from typing import Dict, List, Optional

import httpx
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, StrictInt, field_validator

from ..core.redact import redact
from ..core.restore import RestoreReport, restore_with_report
from ..core.vault import TOKEN_LABELS, VaultStore, check_taken, default_store
from .config import Settings
from .gateway import (
    InvalidChatRequest,
    apply_reasoning_mode,
    redact_chat_request,
    report_payload,
    restore_completion,
    restore_sse,
    summarize,
)

logger = logging.getLogger(__name__)

SESSION_HEADER = "X-Session-Id"
RESTORED_HEADER = "X-DesiRedact-Restored"
MISSING_HEADER = "X-DesiRedact-Missing"
UNKNOWN_HEADER = "X-DesiRedact-Unknown"
REPORT_HEADERS = [RESTORED_HEADER, MISSING_HEADER, UNKNOWN_HEADER]

# Chrome extension ids are 32 letters a-p; localhost on any port, http or https.
CORS_ORIGIN_REGEX = r"chrome-extension://[a-p]{32}|https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?"

_SESSION_ID = Field(min_length=1, max_length=256, description="Client-chosen session id")


class RedactRequest(BaseModel):
    session_id: str = _SESSION_ID
    text: str
    entities: Optional[List[str]] = Field(None, description="Subset of entity types to redact")
    taken: Optional[Dict[str, StrictInt]] = Field(
        None,
        max_length=len(TOKEN_LABELS),
        description="Token numbers already used for this conversation, {label: highest}, e.g. "
        '{"PAN": 1}; new tokens are numbered above them (survives server restarts client-side)',
    )

    @field_validator("taken")
    @classmethod
    def _valid_taken(cls, v: Optional[Dict[str, int]]) -> Optional[Dict[str, int]]:
        return check_taken(v) if v is not None else v


class RestoreRequest(BaseModel):
    session_id: str = _SESSION_ID
    text: str
    expected: Optional[List[str]] = Field(
        None, description="Tokens sent with the prompt (default: every token in the session)"
    )


def error_response(status: int, message: str, code: str, headers: Optional[Dict[str, str]] = None) -> JSONResponse:
    """OpenAI-style error body."""
    err_type = "invalid_request_error" if status < 500 else "server_error"
    return JSONResponse(
        {"error": {"message": message, "type": err_type, "code": code}}, status_code=status, headers=headers
    )


def report_dict(report: RestoreReport) -> Dict[str, List[str]]:
    return {"restored": report.restored, "missing": report.missing, "unknown": report.unknown}


def report_headers(report: RestoreReport) -> Dict[str, str]:
    return {
        RESTORED_HEADER: ",".join(report.restored),
        MISSING_HEADER: ",".join(report.missing),
        UNKNOWN_HEADER: ",".join(report.unknown),
    }


MISSING_KEY_MESSAGE = (
    "GROQ_API_KEY is not set. Copy .env.example to .env, put your Groq API key in it and restart "
    "the server. (/redact and /restore work without a key.)"
)


_MODEL_MISSING = re.compile(r"model\b.*\b(?:does not exist|not found|decommissioned)", re.IGNORECASE | re.DOTALL)


def model_not_found_message(model: str) -> str:
    return (
        f"The upstream LLM has no model '{model}', or your API key cannot use it. Set GROQ_MODEL in "
        f".env to a model your account offers (see https://console.groq.com/docs/models), for example "
        f"openai/gpt-oss-120b, and restart the server."
    )


def _is_model_not_found(status: int, error: Dict) -> bool:
    if error.get("code") == "model_not_found":
        return True
    message = error.get("message")
    return status in (400, 404) and isinstance(message, str) and bool(_MODEL_MISSING.search(message))


def _upstream_error(resp: httpx.Response, headers: Dict[str, str], model: str) -> JSONResponse:
    """Pass an upstream error through with its status; never log its body. An unknown model
    becomes a message that says how to fix it (GROQ_MODEL)."""
    logger.warning("upstream LLM returned HTTP %d", resp.status_code)
    try:
        body = resp.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and isinstance(body.get("error"), dict) and _is_model_not_found(resp.status_code, body["error"]):
        logger.error("upstream LLM does not know model %r; set GROQ_MODEL", model)
        return error_response(404, model_not_found_message(model), "model_not_found", headers)
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return JSONResponse(body, status_code=resp.status_code, headers=headers)
    return error_response(
        502, f"Upstream LLM returned HTTP {resp.status_code}", "upstream_error", headers
    )


def create_app(
    settings: Optional[Settings] = None,
    store: Optional[VaultStore] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> FastAPI:
    """``transport`` replaces the network for the upstream LLM (tests use ``httpx.MockTransport``)."""
    settings = settings if settings is not None else Settings.from_env()
    store = store if store is not None else default_store

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # The upstream client holds pooled connections bound to the event loop that opened them,
        # so it is created and closed on the server's own loop, once per run. (Created lazily
        # inside a request, it broke on the second request under a TestClient used without
        # `with`, which runs each request on a fresh loop: "Event loop is closed".)
        app.state.http = httpx.AsyncClient(
            base_url=settings.groq_base_url,
            timeout=httpx.Timeout(settings.upstream_timeout, connect=10.0),
            transport=transport,
        )
        try:
            yield
        finally:
            await app.state.http.aclose()
            app.state.http = None

    app = FastAPI(title="DesiRedact", version="0.1.0", summary="Indian PII shield for LLM chats", lifespan=lifespan)
    app.state.settings = settings
    app.state.store = store
    app.state.http = None

    def upstream() -> httpx.AsyncClient:
        if app.state.http is None:
            raise RuntimeError(
                "The upstream client is created when the app starts. Run the app under uvicorn, "
                "or in tests use `with TestClient(app) as client:` so its lifespan runs."
            )
        return app.state.http
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=CORS_ORIGIN_REGEX,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", SESSION_HEADER],
        expose_headers=[SESSION_HEADER, *REPORT_HEADERS],
    )

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        # FastAPI's default 422 echoes the offending input back; send field locations only.
        where = "; ".join(".".join(str(p) for p in e.get("loc", ())) + ": " + e.get("msg", "") for e in exc.errors())
        return error_response(422, f"Invalid request: {where}", "invalid_request")

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "model": settings.groq_model,
            "api_key_configured": bool(settings.groq_api_key),
            "sessions": len(store),
            "token_labels": sorted(set(TOKEN_LABELS.values())),
        }

    @app.post("/redact")
    def redact_endpoint(req: RedactRequest):
        try:
            clean, entities = redact(req.text, req.session_id, store, entities=req.entities, taken=req.taken)
        except ValueError as exc:  # entity outside the allow-list
            return error_response(400, str(exc), "invalid_entities")
        logger.info("redact: %s", dict(Counter(e.entity_type for e in entities)))
        return {
            "session_id": req.session_id,
            "text": clean,
            "entities": [e.to_dict() for e in entities],
            "tokens": list(dict.fromkeys(e.token for e in entities)),
        }

    @app.post("/restore")
    def restore_endpoint(req: RestoreRequest):
        report = restore_with_report(req.text, req.session_id, store, expected=req.expected)
        logger.info(
            "restore: %d restored, %d missing, %d unknown",
            len(report.restored), len(report.missing), len(report.unknown),
        )
        return JSONResponse(
            {"session_id": req.session_id, "text": report.text, **report_dict(report)},
            headers=report_headers(report),
        )

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        session_id = (request.headers.get(SESSION_HEADER) or "").strip() or uuid.uuid4().hex
        headers = {SESSION_HEADER: session_id}
        if len(session_id) > 256:
            return error_response(400, f"{SESSION_HEADER} must be at most 256 characters", "invalid_session_id")
        if not settings.groq_api_key:
            logger.error("chat: GROQ_API_KEY is not set")
            return error_response(500, MISSING_KEY_MESSAGE, "missing_api_key", headers)
        try:
            body = json.loads(await request.body())
            redacted = await run_in_threadpool(redact_chat_request, body, session_id, store)
        except ValueError as exc:  # bad JSON or InvalidChatRequest
            message = str(exc) if isinstance(exc, InvalidChatRequest) else "Request body is not valid JSON"
            return error_response(400, message, "invalid_request", headers)

        payload = redacted.body
        payload["model"] = settings.groq_model
        apply_reasoning_mode(payload, settings.groq_model, settings.reasoning_mode)
        auth = {"Authorization": f"Bearer {settings.groq_api_key}"}
        stream = payload.get("stream") is True
        try:
            req = upstream().build_request("POST", "/chat/completions", json=payload, headers=auth)
            resp = await upstream().send(req, stream=stream)
        except httpx.HTTPError as exc:
            logger.warning("upstream LLM unreachable: %s", type(exc).__name__)
            return error_response(502, f"Upstream LLM unreachable ({type(exc).__name__})", "upstream_unreachable", headers)
        if resp.status_code != 200:
            if stream:
                await resp.aread()
                await resp.aclose()
            return _upstream_error(resp, headers, settings.groq_model)
        if stream:

            async def events():
                try:
                    async for event in restore_sse(
                        resp.aiter_lines(), session_id, store, redacted.sent, redacted.counts,
                        reasoning_mode=settings.reasoning_mode,
                    ):
                        yield event
                finally:
                    await resp.aclose()

            return StreamingResponse(
                events(), media_type="text/event-stream", headers={**headers, "Cache-Control": "no-cache"}
            )
        try:
            data = resp.json()
        except ValueError:
            return error_response(502, "Upstream LLM returned invalid JSON", "upstream_error", headers)

        report = restore_completion(data, session_id, store, expected=redacted.sent, reasoning_mode=settings.reasoning_mode)
        data["desiredact"] = report_payload(session_id, redacted.sent, report)
        logger.info("chat: %s", summarize(redacted.counts, report))
        return JSONResponse(data, headers={**headers, **report_headers(report)})

    return app


app = create_app()
