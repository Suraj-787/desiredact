"""OpenAI-compatible gateway logic: redact a chat request, restore the upstream reply.

* Every message is redacted, whatever its role (system, user, earlier assistant turns, tool
  results), in one session: values the client sends back as history get the tokens they had on
  the first turn (session recall in ``redact``). ``content`` may be a string or a list of parts;
  only ``text`` parts are touched.
* The reply's ``message.content`` of every choice is restored. The restore report's ``expected``
  tokens are all tokens sent in this request.

Not handled: ``tool_calls`` arguments and the message ``name`` field pass through unchanged.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..core.redact import redact
from ..core.restore import RestoreReport, restore_with_report
from ..core.vault import VaultStore


class InvalidChatRequest(ValueError):
    """The body is not a usable chat completion request (message is safe to return)."""


@dataclass
class RedactedRequest:
    body: Dict[str, Any]
    sent: List[str] = field(default_factory=list)  # unique tokens, in order of appearance
    counts: Counter = field(default_factory=Counter)  # entity type -> number of spans


def _redact_text(text: str, session_id: str, store: VaultStore, out: RedactedRequest) -> str:
    clean, entities = redact(text, session_id, store)
    for e in entities:
        out.counts[e.entity_type] += 1
        if e.token not in out.sent:
            out.sent.append(e.token)
    return clean


def redact_chat_request(body: Any, session_id: str, store: VaultStore) -> RedactedRequest:
    """Copy of ``body`` with every message's text redacted. Other fields are kept as sent."""
    if not isinstance(body, dict):
        raise InvalidChatRequest("Request body must be a JSON object")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise InvalidChatRequest("'messages' must be a non-empty list")
    out = RedactedRequest(body=dict(body))
    clean_messages = []
    for i, msg in enumerate(messages):
        if not isinstance(msg, dict) or not isinstance(msg.get("role"), str):
            raise InvalidChatRequest(f"messages[{i}] must be an object with a 'role'")
        msg = dict(msg)
        content = msg.get("content")
        if isinstance(content, str):
            msg["content"] = _redact_text(content, session_id, store, out)
        elif isinstance(content, list):
            parts = []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    part = {**part, "text": _redact_text(part["text"], session_id, store, out)}
                parts.append(part)
            msg["content"] = parts
        elif content is not None:
            raise InvalidChatRequest(f"messages[{i}].content must be a string, a list of parts or null")
        clean_messages.append(msg)
    out.body["messages"] = clean_messages
    return out


def merge_reports(reports: Iterable[RestoreReport], expected: List[str], text: str = "") -> RestoreReport:
    """One report for several choices: union of restored / unknown, missing = expected - restored."""
    restored: List[str] = []
    unknown: List[str] = []
    for r in reports:
        restored += [t for t in r.restored if t not in restored]
        unknown += [t for t in r.unknown if t not in unknown]
    seen = set(restored)
    return RestoreReport(text, restored, [t for t in expected if t not in seen], unknown)


def restore_completion(data: Dict[str, Any], session_id: str, store: VaultStore, expected: List[str]) -> RestoreReport:
    """Restore ``choices[*].message.content`` in place; returns the merged report."""
    reports = []
    for choice in data.get("choices") or []:
        message = choice.get("message") if isinstance(choice, dict) else None
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            report = restore_with_report(message["content"], session_id, store, expected=expected)
            message["content"] = report.text
            reports.append(report)
    return merge_reports(reports, expected)


def report_payload(session_id: str, sent: List[str], report: RestoreReport) -> Dict[str, Any]:
    """The ``desiredact`` field added to responses (token names only, never values)."""
    return {
        "session_id": session_id,
        "sent": sent,
        "restored": report.restored,
        "missing": report.missing,
        "unknown": report.unknown,
    }


def summarize(counts: Counter, report: Optional[RestoreReport] = None) -> str:
    """Log line: entity counts and report sizes."""
    line = f"redacted {dict(counts)}"
    if report is not None:
        line += f", restored {len(report.restored)}, missing {len(report.missing)}, unknown {len(report.unknown)}"
    return line
