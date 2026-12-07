"""Utility test: does the LLM keep our tokens, and does the restored reply carry the real values?

    python -m eval.token_preservation            # offline: redact the prompts, no API call
    python -m eval.token_preservation --live     # real gateway + Groq (GROQ_API_KEY from .env)
    python -m eval.token_preservation --live --url http://localhost:8000   # a running server

30 prompts, each asking for a reply that has to repeat the planted values (tables, JSON, letters,
translations, code). Values are synthetic, drawn with eval.generate_dataset's generators.

Offline mode only checks the precondition: which planted values the detector turns into tokens
(a value that is not redacted cannot test preservation). It never touches the network, so the
test suite can run it.

Live mode sends every prompt through /v1/chat/completions (fresh session per prompt) and reports:
  * token preservation: tokens restored in the reply / tokens sent (from the gateway's report)
  * correct restoration: redacted planted values that appear verbatim in the final reply
  * leaks: planted values found in the request that went upstream (in-process mode only; must be 0)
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
from collections import defaultdict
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


def score_case(case: dict, sent: list[str], restored: list[str], reply: str, redacted: set[str],
               upstream_body: str | None) -> dict:
    """Pure scoring of one live exchange."""
    cls, cue = classify_reply(reply)
    planted_redacted = [p for p in case["planted"] if p["text"] in redacted]
    return {
        "id": case["id"],
        "sent": len(sent),
        "restored": len([t for t in sent if t in set(restored)]),
        "planted": len(case["planted"]),
        "planted_redacted": len(planted_redacted),
        "planted_in_reply": sum(1 for p in planted_redacted if p["text"] in reply),
        "leaked_upstream": None if upstream_body is None else sum(
            1 for p in planted_redacted if p["text"] in upstream_body),
        "leftover_tokens": len(TOKEN_SHAPE.findall(reply)),
        "per_label": [(p["label"], p["text"] in reply) for p in planted_redacted],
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
        upstream = "\n".join(rec_transport.bodies[n_bodies:]) if rec_transport else None
        row = score_case(c, report.get("sent", []), report.get("restored", []), reply, redacted, upstream)
        rows.append(row)
        raw.append({"id": c["id"], "prompt": c["prompt"], "reply": reply, "report": report})
        print(f"  {c['id']}: {row['class']:<16} tokens {row['restored']}/{row['sent']} restored, "
              f"values in reply {row['planted_in_reply']}/{row['planted_redacted']}")
        time.sleep(delay)

    print(write_report(rows, raw, out, where))
    return 0


def _rate(a: int, b: int) -> str:
    return f"{a}/{b} = {a / b:.1%}" if b else f"{a}/{b}"


def write_report(rows: list[dict], raw: list[dict], out: Path, where: str) -> str:
    """Write raw replies, CSV and markdown; return the markdown."""
    out.mkdir(parents=True, exist_ok=True)
    by_id = {r["id"]: r for r in rows}
    with open(out / "raw_token_preservation.jsonl", "w", encoding="utf-8") as f:
        for r in raw:
            row = by_id[r["id"]]
            f.write(json.dumps({**r, "class": row["class"], "class_cue": row["class_cue"],
                                "manual_review": "pending"}, ensure_ascii=False) + "\n")
    with open(out / "token_preservation.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[k for k in rows[0] if k != "per_label"])
        w.writeheader()
        for r in rows:
            w.writerow({k: v for k, v in r.items() if k != "per_label"})

    def totals(rs: list[dict]) -> dict:
        return {k: sum(r[k] for r in rs) for k in ("sent", "restored", "planted", "planted_redacted", "planted_in_reply")}

    every = totals(rows)
    engaged = totals([r for r in rows if r["class"] == "engaged"])
    counts = {c: sum(r["class"] == c for r in rows) for c in REPLY_CLASSES}
    leaks = [r["leaked_upstream"] for r in rows if r["leaked_upstream"] is not None]
    by_label = defaultdict(lambda: [0, 0])
    for r in rows:
        for lab, ok in r["per_label"]:
            by_label[lab][0] += ok
            by_label[lab][1] += 1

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
           f"| Planted values redacted before sending | {_rate(every['planted_redacted'], every['planted'])} | "
           f"{_rate(engaged['planted_redacted'], engaged['planted'])} |",
           "",
           f"Prompts with every value back: {sum(r['planted_in_reply'] == r['planted_redacted'] for r in rows)}/{len(rows)}. "
           f"Token-shaped leftovers in final replies: {sum(r['leftover_tokens'] for r in rows)}. "
           f"Planted values seen in upstream requests: {sum(leaks) if leaks else 'not checked (--url)'}.",
           "", "| Entity | Value back in reply (all replies) |", "|---|---:|"]
    md += [f"| {lab} | {a}/{b} |" for lab, (a, b) in sorted(by_label.items())]
    md += ["", "## Manual review", "",
           "Read each reply in `raw_token_preservation.jsonl` (git-ignored) and fill in the verdict: does the "
           "class hold, and does the restored reply make sense?", "",
           "| Case | Class (keyword) | Matched cue | Tokens restored | Values back | Manual verdict |",
           "|---|---|---|---:|---:|---|"]
    md += [f"| {r['id']} | {r['class']} | {r['class_cue'] or '–'} | {r['restored']}/{r['sent']} | "
           f"{r['planted_in_reply']}/{r['planted_redacted']} | pending |" for r in rows]
    text = "\n".join(md) + "\n"
    (out / "token_preservation.md").write_text(text, encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true", help="call the real LLM through the gateway (costs API quota)")
    ap.add_argument("--url", default=None, help="use a running gateway instead of an in-process one")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests (rate limits)")
    args = ap.parse_args(argv)
    cases = build_cases()
    if not args.live:
        return offline(cases)
    return live(cases, args.out, args.url, args.delay)


if __name__ == "__main__":
    sys.exit(main())
