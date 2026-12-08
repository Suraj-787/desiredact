# DesiRedact — Indian PII shield for LLM chats

## What this project is
A local privacy layer that removes Indian personal data from prompts before they reach an LLM
(ChatGPT, Claude, Gemini, Groq), and puts the real values back into the response on the user's machine.

Example:
- User types:  "My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request"
- LLM receives: "My PAN is [PAN_1] and UPI is [UPI_1], draft a refund request"
- User sees the reply with the real PAN and UPI restored.

This is an NLP course (ABL) project. It must show real NLP work (regex + rules + NER + context
scoring + evaluation), not just a wrapper around a library.

## Architecture
```
desiredact/
  core/
    recognizers/      # one file per entity type (custom Presidio recognizers)
    engine.py         # builds the Presidio AnalyzerEngine with default + custom recognizers
    vault.py          # per-session map: real value <-> token, same value -> same token
    redact.py         # redact(text, session_id) -> (clean_text, entities)
    restore.py        # restore(text, session_id) -> text with real values
  server/
    app.py            # FastAPI: /redact, /restore, /v1/chat/completions (OpenAI-compatible gateway)
  extension/          # Chrome extension, Manifest V3
    manifest.json
    content.js        # intercepts send on chat sites, restores tokens in rendered replies
    sites.js          # ALL site-specific CSS selectors live here and only here
    popup.html / popup.js
  eval/
    generate_dataset.py   # synthetic Indian messages with gold labels
    run_eval.py           # per-entity precision / recall / F1, baseline vs ours
    results/
  tests/
```

### Two ways to use it
1. **Gateway mode (build first):** an OpenAI-compatible endpoint on localhost. Request comes in,
   gets redacted, is forwarded to the real LLM (Groq by default, key from `.env`), the response is
   restored and returned. This is the core and is what the evaluation runs against.
2. **Browser mode (demo):** the Chrome extension catches the send action on chatgpt.com / claude.ai,
   calls `localhost:8000/redact`, swaps the text in the input box, then sends. A MutationObserver
   restores tokens in the displayed reply (display only). Show a small preview of what will be sent.
   **Sessions:** one session per conversation, keyed by the chat's address (`chatgpt:<id>`,
   `claude:<id>`). A new chat starts on the tab's session and keeps it once its address appears.
   A token number is never reused within a conversation: the extension sends `taken` (highest
   number per token type it has seen) with `/redact`, so after a server restart or idle expiry
   new values continue above it and old tokens stay tokens instead of showing a wrong value.
   `taken` also covers the token numbers shown in the open chat, so a chat with no stored
   numbers (used before an update, or dropped by the cap) never reuses one.
   The extension stores only session ids, conversation addresses and these numbers (at most 200
   conversations, least recently used dropped), never values or message text. The server
   validates `taken` (known types, 0–99999) and keeps values in memory only.

## Entities
Presidio already ships IN_AADHAAR (with checksum), IN_PAN, IN_VEHICLE_REGISTRATION, IN_VOTER,
IN_PASSPORT, IN_GSTIN. Enable them explicitly and verify each with tests; do not rewrite them.

Our own recognizers (the project's main contribution):
| Entity | Rule |
|---|---|
| UPI_ID | `handle@psp`, PSP from a known list (okhdfcbank, oksbi, okaxis, okicici, ybl, paytm, ibl, axl, upi, apl...). Must NOT match normal emails (`name@gmail.com`). |
| IFSC | 4 letters + `0` + 6 alphanumerics, boosted by context words (IFSC, branch, bank) |
| IN_PHONE | +91 / 0 / bare 10 digits starting 6–9, with common spacing/dash formats |
| BANK_ACCOUNT | 9–18 digits, ONLY with context words (account, a/c, acc no) — otherwise too many false positives |
| IN_DL | state code + RTO + year + number, context-boosted |
| PERSON (Indian names) | spaCy NER often misses Indian names; add a gazetteer of common Indian first names/surnames and a context rule ("my name is", "Mr./Smt./Shri") |
| PIN_CODE | 6 digits starting 1–9, ONLY with address context |

Hard negatives the system must NOT redact: order IDs, invoice numbers, OTP-length numbers in
non-personal context, dates, prices, normal emails for the UPI rule, 12-digit numbers that fail
the Aadhaar checksum.

## Rules for the code
- Python 3.11, FastAPI, Presidio, spaCy (`en_core_web_lg`), pytest. Faker with `en_IN` locale for synthetic data.
- Never log or print raw PII values. Logs show entity type and position only.
- The vault lives in memory per session; no raw values written to disk.
- Test data is 100% synthetic. Never put a real Aadhaar/PAN/phone in fixtures, examples or commits.
- Generate synthetic Aadhaar numbers with a valid Verhoeff check digit, plus invalid ones as negatives.
- Tokens use the format `[TYPE_N]`. Restoration must handle the LLM repeating, reordering or
  slightly reformatting tokens (e.g. `[PAN_1]`, `PAN_1`, `[ PAN_1 ]`).
- Every recognizer gets unit tests: positives, near-misses, hard negatives.
- Keep site selectors for the extension in `extension/sites.js` only; chat UIs change often.
- Allow CORS on the FastAPI server for the extension origin only.

## Evaluation (this is what gets graded — keep it rigorous)
1. `eval/generate_dataset.py`: ~500 synthetic chat-style messages (English, Hinglish, some with
   Kannada/Hindi names), each with gold entity spans. Include ~30% messages with hard negatives.
2. `eval/run_eval.py`: per-entity precision, recall, F1 for
   - Baseline: vanilla Presidio defaults
   - Ours: DesiRedact
   Output a table (CSV + markdown) and a confusion summary of the most common misses.
3. Utility test: for ~50 prompts, check that the LLM keeps the tokens intact and that the restored
   answer still makes sense (token preservation rate).
4. Latency: average ms added per request.

## Build order
1. Core engine + custom recognizers + tests (CLI: `python -m desiredact.core "text"`)
2. Vault + restore + tests
3. FastAPI gateway
4. Eval dataset + eval script, first results table
5. Chrome extension
6. Improve recognizers based on eval misses, re-run eval, keep before/after numbers
7. README with architecture diagram, results table, demo GIF

Finish each step with tests passing before starting the next. After each step, summarise what
changed and what the next step is.

## Git
- Do not add any AI attribution to commits or PRs: no `Co-Authored-By` lines, no
  "Generated with" footers. Commit messages are short and in the imperative.
- `.env`, any API keys, and `eval/results/raw_*` are in `.gitignore`.
