"""OpenAI-compatible gateway logic: redact a chat request, restore the upstream reply.

* Every message is redacted, whatever its role (system, user, earlier assistant turns, tool
  results), in one session: values the client sends back as history get the tokens they had on
  the first turn (session recall in ``redact``). ``content`` may be a string or a list of parts;
  only ``text`` parts are touched.
* The reply's ``message.content`` of every choice is restored. The restore report's ``expected``
  tokens are all tokens sent in this request.
* Reasoning text (``message.reasoning`` / ``delta.reasoning``, or ``reasoning_content`` on other
  OpenAI-compatible servers) follows ``REASONING_MODE``: ``drop`` removes it, ``restore``
  restores it like content, ``keep`` leaves it as received. In ``drop`` mode a gpt-oss request
  also gets ``include_reasoning: false`` so Groq does not generate the field at all. The restore
  report covers ``content`` only. A ``reasoning`` string in a history message is redacted like
  its content.
* Streaming (``stream: true``): each SSE chunk's ``delta.content`` goes through a
  ``StreamRestorer`` per choice, which holds back a token split across chunks until it is
  complete. A choice's held text is flushed into its ``finish_reason`` chunk; anything still held
  when the stream ends goes out in one extra chunk. The restore report is sent last, before
  ``data: [DONE]``, as a chunk with ``choices: []`` and a ``desiredact`` field (as OpenAI does for
  ``usage``); headers are already sent by then.

Not handled: ``tool_calls`` arguments and the message ``name`` field pass through unchanged.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, Iterable, List, Optional, Tuple

from ..core.redact import redact
from ..core.restore import RestoreReport, restore_with_report
from ..core.stream import StreamRestorer
from ..core.vault import VaultStore

logger = logging.getLogger(__name__)


REASONING_FIELDS = ("reasoning", "reasoning_content")


def supports_include_reasoning(model: str) -> bool:
    """Groq: ``include_reasoning`` is the reasoning switch for gpt-oss models, which do not
    support ``reasoning_format`` (https://console.groq.com/docs/reasoning)."""
    return "gpt-oss" in model.lower()


def apply_reasoning_mode(payload: Dict[str, Any], model: str, mode: str) -> None:
    """In ``drop`` mode, ask a gpt-oss model not to return reasoning at all. The two parameters
    are mutually exclusive on Groq, so a client's ``reasoning_format`` is removed."""
    if mode == "drop" and supports_include_reasoning(model):
        payload.pop("reasoning_format", None)
        payload["include_reasoning"] = False


def _apply_to_reasoning(obj: Dict[str, Any], mode: str, fix) -> None:
    """Drop, ``fix`` (restore) or keep each reasoning field of a message / delta."""
    for key in REASONING_FIELDS:
        if key not in obj or mode == "keep":
            continue
        if mode == "drop":
            del obj[key]
        elif isinstance(obj[key], str):
            obj[key] = fix(key, obj[key])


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
        for key in REASONING_FIELDS:  # a client may send earlier reasoning back as history
            if isinstance(msg.get(key), str):
                msg[key] = _redact_text(msg[key], session_id, store, out)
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


def restore_completion(
    data: Dict[str, Any],
    session_id: str,
    store: VaultStore,
    expected: List[str],
    reasoning_mode: str = "drop",
) -> RestoreReport:
    """Restore ``choices[*].message.content`` in place and apply ``reasoning_mode`` to the
    message's reasoning; returns the merged report (content only)."""
    reports = []
    for choice in data.get("choices") or []:
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            continue
        if isinstance(message.get("content"), str):
            report = restore_with_report(message["content"], session_id, store, expected=expected)
            message["content"] = report.text
            reports.append(report)
        _apply_to_reasoning(message, reasoning_mode, lambda _key, text: restore_with_report(text, session_id, store).text)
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


def sse(data: Any) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _chunk_like(last: Optional[Dict[str, Any]], **fields: Any) -> Dict[str, Any]:
    """A chunk with the stream's id / created / model and the given fields."""
    base = {"object": "chat.completion.chunk"}
    for key in ("id", "created", "model", "system_fingerprint"):
        if last and key in last:
            base[key] = last[key]
    return {**base, **fields}


_CHUNK_ENVELOPE = {"id", "object", "created", "model", "system_fingerprint", "choices"}


async def restore_sse(
    lines: AsyncIterator[str],
    session_id: str,
    store: VaultStore,
    sent: List[str],
    counts: Optional[Counter] = None,
    reasoning_mode: str = "drop",
) -> AsyncIterator[str]:
    """Rewrite an upstream SSE stream (as lines) into one with real values restored.

    Content and (in ``restore`` mode) every reasoning field of every choice get their own
    ``StreamRestorer``: the model interleaves them, and a token split in one must not be glued
    to text of the other. In ``drop`` mode a chunk that carried nothing but reasoning is not
    forwarded at all."""
    restorers: Dict[int, StreamRestorer] = {}
    thinking: Dict[Tuple[int, str], StreamRestorer] = {}
    last: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

    def restorer(table, key) -> StreamRestorer:
        if key not in table:
            table[key] = StreamRestorer(session_id, store)
        return table[key]

    try:
        async for line in lines:
            if not line.startswith("data:"):
                continue  # blank separators, comments, event names
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if not isinstance(chunk, dict):
                continue
            only_reasoning_dropped = False
            if isinstance(chunk.get("choices"), list):
                last = chunk
                only_reasoning_dropped = bool(chunk["choices"]) and set(chunk) <= _CHUNK_ENVELOPE
                for choice in chunk["choices"]:
                    if not isinstance(choice, dict):
                        continue
                    index = choice.get("index", 0)
                    delta = choice.get("delta")
                    if not isinstance(delta, dict):
                        delta = choice["delta"] = {}
                    had_reasoning = any(k in delta for k in REASONING_FIELDS)
                    if isinstance(delta.get("content"), str):
                        delta["content"] = restorer(restorers, index).feed(delta["content"])
                    else:
                        restorer(restorers, index)  # every choice gets a report entry
                    _apply_to_reasoning(
                        delta, reasoning_mode, lambda key, text: restorer(thinking, (index, key)).feed(text)
                    )
                    finished = choice.get("finish_reason") is not None
                    if finished:
                        tail = restorers[index].flush()
                        if tail:
                            delta["content"] = (delta.get("content") or "") + tail
                        for (i, key), r in thinking.items():
                            if i == index and (tail := r.flush()):
                                delta[key] = (delta.get(key) or "") + tail
                    if not (had_reasoning and not delta and not finished):
                        only_reasoning_dropped = False
            if only_reasoning_dropped:
                continue
            yield sse(chunk)  # also passes upstream error events through
    except Exception as exc:  # the upstream connection broke mid-stream
        error = type(exc).__name__
        logger.warning("upstream stream failed: %s", error)

    tails: Dict[int, Dict[str, str]] = {}
    for (index, key), r in sorted(thinking.items()):
        if t := r.flush():
            tails.setdefault(index, {})[key] = t
    for index, r in sorted(restorers.items()):
        if t := r.flush():
            tails.setdefault(index, {})["content"] = t
    if tails:
        yield sse(_chunk_like(last, choices=[
            {"index": i, "delta": d, "finish_reason": None} for i, d in sorted(tails.items())
        ]))
    if error:
        yield sse({"error": {"message": f"Upstream stream failed ({error})", "type": "server_error",
                             "code": "upstream_stream_error"}})
    report = merge_reports((r.report(sent) for r in restorers.values()), sent)
    yield sse(_chunk_like(last, choices=[], desiredact=report_payload(session_id, sent, report)))
    yield "data: [DONE]\n\n"
    logger.info("chat (stream): %s", summarize(counts or Counter(), report))
