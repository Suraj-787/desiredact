"""DesiRedact local server.

* ``GET  /health``    liveness, configured model, whether an API key is set.
* ``POST /redact``    ``{session_id, text, entities?}`` -> clean text + entity records (extension).
* ``POST /restore``   ``{session_id, text, expected?}`` -> text with real values + restore report.

Run: ``uvicorn desiredact.server.app:app --port 8000``.

Privacy rules: request and response bodies are never logged (entity types, counts and token
names only); the vault is the in-memory ``VaultStore``. CORS admits only Chrome extensions and
localhost pages.

Restore report: every response that restores text carries the token names it restored, the
expected tokens that never appeared (missing) and token-shaped text the session does not know
(unknown), in the ``X-DesiRedact-*`` headers and in the JSON body. Token names hold no PII.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import Dict, List, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..core.redact import redact
from ..core.restore import RestoreReport, restore_with_report
from ..core.vault import VaultStore, default_store
from .config import Settings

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


def create_app(settings: Optional[Settings] = None, store: Optional[VaultStore] = None) -> FastAPI:
    settings = settings if settings is not None else Settings.from_env()
    store = store if store is not None else default_store

    app = FastAPI(title="DesiRedact", version="0.1.0", summary="Indian PII shield for LLM chats")
    app.state.settings = settings
    app.state.store = store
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
        }

    @app.post("/redact")
    def redact_endpoint(req: RedactRequest):
        try:
            clean, entities = redact(req.text, req.session_id, store, entities=req.entities)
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

    return app


app = create_app()
