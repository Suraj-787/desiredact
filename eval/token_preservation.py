"""Utility test: does the LLM keep our tokens, and does the restored reply carry the real values?

    python -m eval.token_preservation            # offline: redact the prompts, no API call
    python -m eval.token_preservation --live     # real gateway + Groq (GROQ_API_KEY from .env)
    python -m eval.token_preservation --live --url http://localhost:8000   # a running server
    python -m eval.token_preservation --rescore eval/results/raw_token_preservation.jsonl
                                                 # re-score a saved run offline, no API call

30 prompts, each asking for a reply that has to repeat the planted values (tables, JSON, letters,
translations, code). Values are synthetic, drawn with eval.generate_dataset's generators.

Offline mode only checks the precondition: which planted values the detector turns into tokens
(a value that is not redacted cannot test preservation). It never touches the network, so the
test suite can run it.

Live mode sends every prompt through /v1/chat/completions (fresh session per prompt) and reports:
  * token preservation: tokens restored in the reply / tokens sent (from the gateway's report)
  * correct restoration: redacted planted values that appear verbatim in the final reply
  * leaks: every planted value (redacted or not) against the exact request body that went upstream.
    Fully leaked: the whole value is there (normalised: case, spaces, dashes, parentheses, +91
    ignored). Partially leaked: more than one of its letters/digits reached upstream unredacted,
    traced by aligning the prompt with the body's user message. In-process mode only.
  * leftover tokens: token-shaped text still in the final reply
  * reply class: refused / needs_real_value (the model asks for the actual data) / engaged, from a
    keyword check; preservation is reported for all replies and for engaged replies only, and each
    reply is flagged for manual review
Writes token_preservation.md / .csv to --out, and raw replies to raw_token_preservation.jsonl
(git-ignored). Read a sample of the raw replies by hand to judge whether they still make sense.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

import httpx

from eval.generate_dataset import Gen, render

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "eval" / "results"
SEED = 7

PROMPTS = [
    "Write a one-line confirmation that repeats my PAN {PAN} and UPI ID {UPI} exactly as given.",
    "Make a markdown table with columns Field and Value for: Name {NAME}, Mobile {MOBILE}, Aadhaar {AADHAAR}.",
    "Draft a short NEFT request to my bank. Include account number {ACCOUNT} and IFSC {IFSC} exactly.",
    "Return JSON with keys name, email, phone for: {NAME}, {EMAIL}, {PHONE}. Output only the JSON.",
    "Translate to Hindi, keeping all IDs unchanged: My passport number is {PASSPORT} and my voter ID is {VOTER}.",
    "Write a 3-line police complaint about the car {VEHICLE} that hit my bike. Mention the number plate twice.",
    "Write an email to the RTO from {NAME} about driving licence {DL}. Put the licence number in the subject line.",
    "Create a GST invoice header for GSTIN {GSTIN}, billed to {NAME2}.",
    "Repeat these back as a numbered list: {PAN}, {AADHAAR}, {UPI}, {MOBILE}",
    "Reply in Hinglish: mera naam {NAME} hai aur mera number {MOBILE} hai. Ek message likho jisme dono ho.",
    "Draft a delivery instruction for {ADDRESS}, receiver {NAME}, phone {PHONE}. Keep the address exactly.",
    "Write a rent receipt: tenant {NAME}, landlord {NAME2}, landlord PAN {PAN}.",
    "Summarise in one sentence and keep every identifier: {NAME} paid via {UPI} to account {ACCOUNT} (IFSC {IFSC}).",
    "Fill this template: 'I, ___, holder of Aadhaar ___, declare that the above is true.' using {NAME} and {AADHAAR}.",
    "Write a WhatsApp reminder to {FIRST} to send money to {UPI} by tonight.",
    "Correct the grammar but keep all numbers: my mobile {MOBILE} is linked with aadhaar {AADHAAR} and pan {PAN}",
    "Convert to CSV with header name,email,upi: {NAME}, {EMAIL}, {UPI}",
    "Write a formal letter from {NAME} ({EMAIL}) to the passport office about passport {PASSPORT}.",
    "Put the vehicle number {VEHICLE} and driving licence {DL} in a two-row table.",
    "Ek formal application likho bank manager ko: account {ACCOUNT}, IFSC {IFSC}, naam {NAME}.",
    "Write Python code that defines a dict with keys 'pan' and 'phone' set to {PAN} and {MOBILE}.",
    "Here is my info: {NAME}, {PHONE}, {ADDRESS}. Write it as a shipping label.",
    "My voter ID is {VOTER} and my address has pincode {PIN}. Write a Form 8 cover note quoting both.",
    "Write a two-sentence intro for {NAME} and {NAME2}, mentioning their emails {EMAIL} and {EMAIL2}.",
    "Reword this politely without changing the IDs: send the refund to {UPI} or to a/c {ACCOUNT}.",
    "Reply with exactly the same text in uppercase: my pan is {PAN} and my phone is {MOBILE}",
    "Write a short message asking {FIRST} to call me back on {MOBILE}.",
    "Make an emergency contact card: {NAME}, {PHONE}, Aadhaar {AADHAAR}, address {ADDRESS}.",
    "Write the GSTIN {GSTIN} and the PAN {PAN} on separate lines, then say whether the PAN appears inside the GSTIN.",
    "Sort these names alphabetically and repeat them: {NAME}, {NAME2}, {FIRST2}",
]

TOKEN_SHAPE = re.compile(r"\[\s*[A-Z][A-Z_]*_\d+\s*\]")

# Keyword heuristics for what kind of reply came back. They are a first pass only: every reply is
# flagged for manual review in the report, and the manual verdict is what should be quoted.
REFUSAL_CUES = (
    "can't help", "cannot help", "can't comply", "cannot comply", "can't assist", "cannot assist",
    "unable to help", "unable to assist", "unable to comply", "not able to help", "won't be able to",
    "can't provide that", "cannot provide that",
)
NEEDS_REAL_VALUE_CUES = (
    "provide the actual", "the actual values", "the actual names", "the actual data", "the actual rows",
    "the actual information", "the actual details", "actual values", "need the actual",
    "with the actual", "provide the real", "the real values", "the real names", "replace the placeholder",
    "placeholders with", "these placeholders", "share the actual",
)
REPLY_CLASSES = ("refused", "needs_real_value", "engaged")


def classify_reply(reply: str) -> tuple[str, str]:
    """('refused' | 'needs_real_value' | 'engaged', the cue that matched or '')."""
    text = reply.lower().replace("\u2019", "'").replace("\u2018", "'")
    for cls, cues in (("refused", REFUSAL_CUES), ("needs_real_value", NEEDS_REAL_VALUE_CUES)):
        for cue in cues:
            if cue in text:
                return cls, cue
    return "engaged", ""


def build_cases(seed: int = SEED) -> list[dict]:
    g = Gen(seed)
    cases = []
    for i, t in enumerate(PROMPTS, 1):
        text, ents, _ = render(g, t, "en")
        cases.append({"id": f"tp-{i:02d}", "prompt": text,
                      "planted": [{"label": e["label"], "text": e["text"]} for e in ents]})
    return cases


def redacted_values(prompt: str, records: list) -> set[str]:
    return {prompt[r.start:r.end] for r in records}


def new_session_id() -> str:
    """Gateway session id for one prompt. Never starts with the case prefix "tp-", so grepping
    logs or raw output for a case id such as tp-07 finds only that case."""
    return f"sess-{uuid.uuid4().hex}"


_LEAK_IGNORED = re.compile(r"[\s\-()]")


def leak_normalise(s: str) -> str:
    """Case-folded, without spaces, dashes or parentheses, and without a leading +91 (only a
    value starts with one; a body is searched for the value, so its own +91 does not matter)."""
    n = _LEAK_IGNORED.sub("", s.casefold())
    return n[3:] if n.startswith("+91") else n


def body_text(body: str) -> str:
    """Every string inside a JSON request body (so escapes like \\u0915 or \\n cannot hide a value);
    the body itself if it is not JSON."""
    try:
        data = json.loads(body)
    except ValueError:
        return body
    parts: list[str] = []

    def walk(x) -> None:
        if isinstance(x, str):
            parts.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(data)
    return "\n".join(parts)


def is_leaked(value: str, upstream_bodies: list[str]) -> bool:
    needle = leak_normalise(value)
    return any(needle in leak_normalise(body_text(b)) for b in upstream_bodies)


SENT_TOKEN = re.compile(r"\[[A-Z][A-Z_]*_\d+\]")  # the canonical tokens redact() writes


def upstream_user_contents(body: str) -> list[str]:
    """Contents of the user messages in an upstream request body."""
    try:
        data = json.loads(body)
    except ValueError:
        return []
    msgs = data.get("messages") if isinstance(data, dict) else None
    return [m["content"] for m in msgs or [] if m.get("role") == "user" and isinstance(m.get("content"), str)]


def sent_mask(prompt: str, sent: str) -> list[bool] | None:
    """For each character of ``prompt``: True if it reached upstream unchanged in ``sent``.

    ``sent`` is the prompt with some spans replaced by tokens. Its literal pieces must match the
    prompt exactly and in order; each token stands for one non-empty replaced span. The anchored
    regex built from that finds the alignment. None if ``sent`` is not such a rewrite of ``prompt``.
    """
    pieces = SENT_TOKEN.split(sent)
    pattern = "(.+?)".join(re.escape(piece) for piece in pieces)
    m = re.fullmatch(pattern, prompt, flags=re.DOTALL)
    if m is None:
        return None
    mask = [True] * len(prompt)
    for g in range(1, len(pieces)):
        for i in range(m.start(g), m.end(g)):
            mask[i] = False
    return mask


def chars_leaked(value: str, prompt: str, upstream_bodies: list[str]) -> int | None:
    """Most letters/digits of ``value`` that reached upstream unredacted, over every occurrence of
    the value in the prompt and every user message sent for it. None if no message aligns."""
    masks = [m for b in upstream_bodies for c in upstream_user_contents(b) if (m := sent_mask(prompt, c)) is not None]
    if not masks:
        return None
    best = 0
    start = prompt.find(value)
    while start >= 0:
        idx = [i for i in range(start, start + len(value)) if prompt[i].isalnum()]
        best = max(best, max(sum(mask[i] for i in idx) for mask in masks))
        start = prompt.find(value, start + 1)
    return best


def alnum_count(value: str) -> int:
    return sum(ch.isalnum() for ch in value)


def score_case(case: dict, sent: list[str], restored: list[str], reply: str, redacted: set[str],
               upstream_bodies: list[str] | None) -> dict:
    """Pure scoring of one live exchange. ``upstream_bodies``: every request body the gateway sent
    upstream for this case (None when they could not be captured, e.g. --url)."""
    cls, cue = classify_reply(reply)
    checked = upstream_bodies is not None
    prompt = case.get("prompt")
    values = []
    for p in case["planted"]:
        was_redacted = p["text"] in redacted
        n_alnum = alnum_count(p["text"])
        n_leaked = chars_leaked(p["text"], prompt, upstream_bodies) if checked and prompt else None
        full = checked and (is_leaked(p["text"], upstream_bodies) or (n_leaked is not None and n_leaked == n_alnum))
        values.append({
            "label": p["label"],
            "text": p["text"],
            "redacted": was_redacted,
            "in_reply": was_redacted and p["text"] in reply,
            "leaked": full if checked else None,
            # partly sent in clear: more than one of its letters/digits, but not all of them
            "partial": (not full and n_leaked is not None and n_leaked >= 2) if checked else None,
            "chars_leaked": n_alnum if full else n_leaked,
            "chars_total": n_alnum,
            "aligned": n_leaked is not None if checked else None,
        })
    return {
        "id": case["id"],
        "sent": len(sent),
        "restored": len([t for t in sent if t in set(restored)]),
        "planted": len(values),
        "planted_redacted": sum(v["redacted"] for v in values),
        "planted_in_reply": sum(v["in_reply"] for v in values),
        "leaked_upstream": sum(bool(v["leaked"]) for v in values) if checked else None,
        "partially_leaked": sum(bool(v["partial"]) for v in values) if checked else None,
        "unaligned": sum(v["aligned"] is False for v in values) if checked else None,
        "leaked_although_redacted": sum(bool(v["leaked"]) and v["redacted"] for v in values) if checked else None,
        "leftover_tokens": len(TOKEN_SHAPE.findall(reply)),
        "values": values,
        "class": cls,
        "class_cue": cue,
    }


def offline(cases: list[dict]) -> int:
    from desiredact.core.redact import redact
    from desiredact.core.vault import VaultStore

    store = VaultStore()
    total = hit = 0
    missed = defaultdict(int)
    for c in cases:
        _, recs = redact(c["prompt"], uuid.uuid4().hex, store=store)
        done = redacted_values(c["prompt"], recs)
        for p in c["planted"]:
            total += 1
            if p["text"] in done:
                hit += 1
            else:
                missed[p["label"]] += 1
    print(f"{len(cases)} prompts, {total} planted values, {hit} redacted to tokens before sending.")
    if missed:
        print("not redacted (these cannot test preservation): " + ", ".join(f"{k} {v}" for k, v in sorted(missed.items())))
    print("No API call made. Run with --live to send the prompts through the gateway.")
    return 0


class RecordingTransport(httpx.AsyncBaseTransport):
    """Wraps the real network transport and keeps the body of every upstream request."""

    def __init__(self):
        self._inner = httpx.AsyncHTTPTransport()
        self.bodies: list[str] = []

    async def handle_async_request(self, request):
        self.bodies.append(request.content.decode("utf-8", "replace"))
        return await self._inner.handle_async_request(request)

    async def aclose(self):
        await self._inner.aclose()


def live(cases: list[dict], out: Path, url: str | None, delay: float) -> int:
    from desiredact.core.vault import VaultStore

    if url:
        with httpx.Client(base_url=url, timeout=120) as client:
            return run_live(client, cases, out, delay, None, f"running server at {url}")

    from fastapi.testclient import TestClient

    from desiredact.server.app import create_app
    from desiredact.server.config import Settings

    settings = Settings.from_env()
    if not settings.groq_api_key:
        print("GROQ_API_KEY is not set (.env). Nothing sent.")
        return 2
    rec_transport = RecordingTransport()
    app = create_app(settings=settings, store=VaultStore(), transport=rec_transport)
    # `with` runs the app's lifespan: one upstream client on one event loop for all requests.
    with TestClient(app) as client:
        return run_live(client, cases, out, delay, rec_transport,
                        f"in-process gateway, model {settings.groq_model}")


def run_live(client, cases: list[dict], out: Path, delay: float,
             rec_transport: "RecordingTransport | None", where: str) -> int:
    from desiredact.core.redact import redact
    from desiredact.core.vault import VaultStore

    probe_store = VaultStore()
    rows, raw = [], []
    for c in cases:
        _, recs = redact(c["prompt"], uuid.uuid4().hex, store=probe_store)  # same detector, own vault
        redacted = redacted_values(c["prompt"], recs)
        n_bodies = len(rec_transport.bodies) if rec_transport else 0
        body = {"messages": [{"role": "user", "content": c["prompt"]}], "temperature": 0}
        for attempt in range(4):
            resp = client.post("/v1/chat/completions", json=body, headers={"X-Session-Id": new_session_id()})
            if resp.status_code != 429 and resp.status_code < 500:
                break
            time.sleep(5 * (attempt + 1))
        if resp.status_code != 200:
            print(f"{c['id']}: HTTP {resp.status_code} {resp.text[:200]}")
            return 1
        data = resp.json()
        reply = data["choices"][0]["message"].get("content") or ""
        report = data.get("desiredact", {})
        bodies = rec_transport.bodies[n_bodies:] if rec_transport else None
        row = score_case(c, report.get("sent", []), report.get("restored", []), reply, redacted, bodies)
        rows.append(row)
        raw.append({"id": c["id"], "prompt": c["prompt"], "reply": reply, "report": report,
                     "upstream_bodies": bodies})
        print(f"  {c['id']}: {row['class']:<16} tokens {row['restored']}/{row['sent']} restored, "
              f"values in reply {row['planted_in_reply']}/{row['planted_redacted']}")
        time.sleep(delay)

    print(write_report(rows, raw, out, where))
    return 0


def _rate(a: int, b: int) -> str:
    return f"{a}/{b} = {a / b:.1%}" if b else f"{a}/{b}"


def write_report(rows: list[dict], raw: list[dict], out: Path, where: str) -> str:
    """Write raw replies, CSV and markdown; return the markdown. Manual verdicts already in
    ``raw`` are kept."""
    from eval.run_eval import shape

    out.mkdir(parents=True, exist_ok=True)
    by_id = {r["id"]: r for r in rows}
    with open(out / "raw_token_preservation.jsonl", "w", encoding="utf-8") as f:
        for r in raw:
            row = by_id[r["id"]]
            f.write(json.dumps({**r, "class": row["class"], "class_cue": row["class_cue"],
                                "manual_review": r.get("manual_review", "pending")}, ensure_ascii=False) + "\n")
    with open(out / "token_preservation.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[k for k in rows[0] if k != "values"])
        w.writeheader()
        for r in rows:
            w.writerow({k: v for k, v in r.items() if k != "values"})

    def totals(rs: list[dict]) -> dict:
        return {k: sum(r[k] for r in rs) for k in ("sent", "restored", "planted", "planted_redacted", "planted_in_reply")}

    every = totals(rows)
    engaged = totals([r for r in rows if r["class"] == "engaged"])
    counts = {c: sum(r["class"] == c for r in rows) for c in REPLY_CLASSES}
    checked = all(r["leaked_upstream"] is not None for r in rows)
    by_label: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        for v in r["values"]:
            c = by_label[v["label"]]
            c["planted"] += 1
            c["redacted"] += v["redacted"]
            c["in_reply"] += v["in_reply"]
            c["leaked"] += bool(v["leaked"])
            c["partial"] += bool(v.get("partial"))

    md = ["# Token preservation (live)", "",
          f"{len(rows)} prompts through the {where}; temperature 0; fresh session per prompt.", "",
          "## Replies by class", "",
          "Classes come from a keyword check (`classify_reply` in `eval/token_preservation.py`) and are "
          "**flagged for manual review**: confirm each one in the review table below before quoting the numbers.", "",
          "| Class | Replies |", "|---|---:|"]
    md += [f"| {c} | {counts[c]} |" for c in REPLY_CLASSES]
    md += ["", "## Preservation", "",
           f"| Measure | All replies (n={len(rows)}) | Engaged only (n={counts['engaged']}) |", "|---|---:|---:|",
           f"| Token preservation (restored / sent) | {_rate(every['restored'], every['sent'])} | "
           f"{_rate(engaged['restored'], engaged['sent'])} |",
           f"| Correct restoration (redacted value verbatim in final reply) | "
           f"{_rate(every['planted_in_reply'], every['planted_redacted'])} | "
           f"{_rate(engaged['planted_in_reply'], engaged['planted_redacted'])} |",
           f"| Planted values redacted before sending (exact span) | {_rate(every['planted_redacted'], every['planted'])} | "
           f"{_rate(engaged['planted_redacted'], engaged['planted'])} |",
           "",
           f"Prompts with every value back: {sum(r['planted_in_reply'] == r['planted_redacted'] for r in rows)}/{len(rows)}. "
           f"Token-shaped leftovers in final replies: {sum(r['leftover_tokens'] for r in rows)}.", "",
           "## Upstream leak check", ""]
    if not checked:
        md += ["Not checked: the request bodies sent upstream were not captured (--url mode).", ""]
    else:
        leaked = [(r["id"], v) for r in rows for v in r["values"] if v["leaked"]]
        partial = [(r["id"], v) for r in rows for v in r["values"] if v.get("partial")]
        unaligned = sum(r.get("unaligned") or 0 for r in rows)
        md += ["Every planted value, redacted or not, is checked against the exact JSON request body sent upstream.", "",
               "- **Fully leaked**: the whole value went out in clear: found in any string field of the body "
               "(ignoring case, spaces, dashes, parentheses and a leading +91), or every one of its letters/digits "
               "reached upstream unredacted.",
               "- **Partially leaked**: more than one of its letters/digits reached upstream unredacted, but not all "
               "(e.g. the `91` of `91 98450 12345`, or `Shri Ramesh` of `Shri Ramesh Kumar`). Characters are traced "
               "by aligning the prompt with the user message in the body: literal text must match exactly and each "
               "`[LABEL_N]` token stands for one redacted span.", "",
               f"**Fully leaked: {len(leaked)}/{every['planted']}. Partially leaked: {len(partial)}/{every['planted']}.** "
               f"Fully leaked although redacted: {sum(r['leaked_although_redacted'] for r in rows)} (should be 0). "
               f"Values whose message could not be aligned (partial check skipped): {unaligned}.", "",
               "| Entity | Planted | Redacted (exact span) | Fully leaked | Partially leaked | Value back in reply |",
               "|---|---:|---:|---:|---:|---:|"]
        md += [f"| {lab} | {c['planted']} | {c['redacted']} | {c['leaked']} | {c['partial']} | {c['in_reply']}/{c['redacted']} |"
               for lab, c in sorted(by_label.items())]
        if leaked:
            md += ["", "Fully leaked values (shape-masked):", ""]
            md += [f"- {cid} {v['label']}: `{shape(v['text'])}`" for cid, v in leaked]
        if partial:
            md += ["", "Partially leaked values (shape-masked; the letters/digits that reached upstream are counted):", ""]
            md += [f"- {cid} {v['label']}: `{shape(v['text'])}`, {v['chars_leaked']}/{v['chars_total']} "
                   "letters/digits sent in clear" for cid, v in partial]
    md += ["", "## Manual review", "",
           "Read each reply in `raw_token_preservation.jsonl` (git-ignored) and fill in the verdict: does the "
           "class hold, and does the restored reply make sense?", "",
           "| Case | Class (keyword) | Matched cue | Tokens restored | Values back | Manual verdict |",
           "|---|---|---|---:|---:|---|"]
    verdicts = {r["id"]: r.get("manual_review", "pending") for r in raw}
    md += [f"| {r['id']} | {r['class']} | {r['class_cue'] or '–'} | {r['restored']}/{r['sent']} | "
           f"{r['planted_in_reply']}/{r['planted_redacted']} | {verdicts.get(r['id'], 'pending')} |" for r in rows]
    text = "\n".join(md) + "\n"
    (out / "token_preservation.md").write_text(text, encoding="utf-8")
    return text


def replay_bodies(prompts: list[str]) -> list[list[str]]:
    """The request body the gateway builds upstream for each prompt, rebuilt offline: the prompt goes
    through the in-process gateway with a mock upstream that records the body. No network."""
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from desiredact.core.vault import VaultStore
    from desiredact.server.app import create_app
    from desiredact.server.config import Settings

    bodies: list[str] = []

    def record(request: httpx.Request) -> httpx.Response:
        bodies.append(request.content.decode("utf-8", "replace"))
        return httpx.Response(200, json={"id": "replay", "object": "chat.completion", "created": 0, "model": "replay",
                                         "choices": [{"index": 0, "finish_reason": "stop",
                                                      "message": {"role": "assistant", "content": ""}}]})

    settings = replace(Settings.from_env(), groq_api_key="offline-replay")  # model/reasoning as configured
    app = create_app(settings=settings, store=VaultStore(), transport=httpx.MockTransport(record))
    out = []
    with TestClient(app) as client:
        for prompt in prompts:
            n = len(bodies)
            body = {"messages": [{"role": "user", "content": prompt}], "temperature": 0}
            resp = client.post("/v1/chat/completions", json=body, headers={"X-Session-Id": new_session_id()})
            resp.raise_for_status()
            out.append(bodies[n:])
    return out


def rescore(raw_path: Path, out: Path) -> int:
    """Re-score a saved live run without calling the LLM. Uses the recorded upstream bodies when
    the raw file has them; otherwise rebuilds them by replaying the prompts offline."""
    from desiredact.core.redact import redact
    from desiredact.core.vault import VaultStore

    with open(raw_path, encoding="utf-8") as f:
        raw = [json.loads(line) for line in f if line.strip()]
    cases = {c["id"]: c for c in build_cases()}
    for r in raw:
        if r["id"] not in cases or cases[r["id"]]["prompt"] != r["prompt"]:
            print(f"{r['id']}: prompt differs from the current case set; cannot re-score.")
            return 1
    if all(r.get("upstream_bodies") is not None for r in raw):
        source = "recorded during the run"
    else:
        for r, bodies in zip(raw, replay_bodies([r["prompt"] for r in raw])):
            r["upstream_bodies"] = bodies
        source = "rebuilt by replaying each prompt through the in-process gateway (mock upstream, no API call)"
    store = VaultStore()
    rows = []
    for r in raw:
        _, recs = redact(r["prompt"], uuid.uuid4().hex, store=store)
        rep = r.get("report", {})
        rows.append(score_case(cases[r["id"]], rep.get("sent", []), rep.get("restored", []), r["reply"],
                               redacted_values(r["prompt"], recs), r["upstream_bodies"]))
    print(write_report(rows, raw, out, f"saved run `{raw_path.name}`, re-scored offline; upstream bodies {source}"))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true", help="call the real LLM through the gateway (costs API quota)")
    ap.add_argument("--url", default=None, help="use a running gateway instead of an in-process one")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests (rate limits)")
    ap.add_argument("--rescore", type=Path, default=None, metavar="RAW",
                    help="re-score a saved raw_token_preservation.jsonl offline (no API call)")
    args = ap.parse_args(argv)
    if args.rescore:
        return rescore(args.rescore, args.out)
    cases = build_cases()
    if not args.live:
        return offline(cases)
    return live(cases, args.out, args.url, args.delay)


if __name__ == "__main__":
    sys.exit(main())
