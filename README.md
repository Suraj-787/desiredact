# DesiRedact: Indian PII shield for LLM chats

DesiRedact removes Indian personal data (PAN, Aadhaar, UPI IDs, IFSC, phone numbers, bank
accounts, names, ...) from prompts on your machine before they reach an LLM. When the reply
comes back, it puts the real values back in, also on your machine.

```
You type:      My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request
LLM receives:  My PAN is [PAN_1] and UPI is [UPI_1], draft a refund request
You see:       the reply, with ABCPK1234F and ritvik@okhdfcbank restored
```

All examples and test data in this repository are synthetic.

> **Demo GIF goes here.** Record the extension on chatgpt.com: type a message with a fake PAN
> and UPI ID, show the *Check before sending* preview, send, and show the reply with the real
> values restored. Save it as `docs/demo.gif` and replace this note with
> `![DesiRedact demo](docs/demo.gif)`.

**Contents:** [Problem](#the-problem) · [Architecture](#architecture) ·
[Recognizers](#how-each-recognizer-works) · [Setup](#setup) · [Server and gateway](#local-server-and-gateway) ·
[Extension](#browser-extension-chatgpt-and-claude) · [Results](#results) ·
[Limitations](#limitations) · [Tests](#tests)

## The problem

People paste their own and other people's identifiers into chat assistants every day: "here is
my PAN and account number, write the refund email", "fix this KYC form for Ramesh, Aadhaar
...". The text goes to a server abroad, may be kept in chat history, and may be read by
reviewers or used for training, depending on the provider and the account settings.

For India this matters for two reasons:

- **The identifiers are high-value.** Aadhaar, PAN, UPI IDs and bank details are used for KYC,
  payments and tax. A leaked set of them is enough for many frauds.
- **The DPDP Act, 2023.** India's Digital Personal Data Protection Act treats any data about an
  identifiable person as personal data. Organisations (data fiduciaries) may process it only for
  a stated purpose and only as much as that purpose needs. An employee who pastes customer
  records into a public chatbot sends that data to a third party for a purpose the customer
  never agreed to.

General-purpose PII tools do not handle Indian text well. Out of the box, Microsoft Presidio
(the open-source detector this project builds on) finds about a third of the Indian PII in our
test data, and it falsely redacts something in about a quarter of messages that contain no PII
at all ([results](#results)). It has no UPI, IFSC, Indian phone, bank account, PIN code or
driving licence recognizer, its English NER misses many Indian names, and it reads Hinglish
words such as "bhai" or "kal" as people.

DesiRedact detects these values locally, replaces each with a stable token such as `[PAN_1]`,
and restores the reply so the user never has to deal with tokens. The LLM still sees what
kind of value was there, so it can still write the refund email.

## Architecture

```mermaid
flowchart LR
    subgraph Browser["Browser: chatgpt.com / claude.ai"]
        U(["You press Send"]) --> CS["Content script send.js<br/>catches the send,<br/>shows the preview"]
        OBS["Content script restore.js<br/>MutationObserver on the reply"]
        BG["Background worker<br/>background.js<br/>only part that calls localhost"]
        CS <-->|"raw text / clean text"| BG
        OBS <-->|"reply with tokens / real values"| BG
    end

    subgraph Local["Your machine: FastAPI on localhost:8000"]
        API["/redact and /restore"]
        DET["Detector<br/>regex + rules + spaCy NER<br/>+ context cues"]
        VAULT[("Vault, in memory<br/>value to token, per session")]
        RST["Restore<br/>tokens to values,<br/>tolerant of PAN_1, [ PAN_1 ]"]
        GW["/v1/chat/completions<br/>OpenAI-compatible gateway"]
        API --> DET --> VAULT
        API --> RST
        RST --> VAULT
        GW -->|"redact every message"| DET
        GW -->|"restore the reply"| RST
    end

    BG <-->|"POST /redact, /restore"| API
    CS -->|"only tokens leave the machine"| LLM["LLM provider"]
    LLM -->|"reply with tokens"| OBS
    APP(["Any OpenAI client"]) <--> GW
    GW <-->|"tokens only"| GROQ["Groq or any<br/>OpenAI-compatible API"]
```

There are two ways to use it:

1. **Gateway mode.** An OpenAI-compatible endpoint on localhost. A request comes in, every
   message is redacted, the request is forwarded to the real LLM (Groq by default), and the
   reply is restored before it is returned. The evaluation runs against this mode.
2. **Browser mode.** A Chrome extension for chatgpt.com and claude.ai. It catches the send,
   asks the local server to redact the text, shows you exactly what will be sent, and then
   sends it. A MutationObserver restores the tokens in the displayed reply (display only).

```
desiredact/
  core/
    recognizers/   one module per entity type, plus shared context rules and word lists
    engine.py      Presidio AnalyzerEngine with our recognizers, overlap priority, context boost
    vault.py       per-session map: real value <-> token, same value -> same token
    redact.py      redact(text, session_id) -> (clean_text, entities)
    restore.py     restore(text, session_id) -> text with real values, plus a report
  server/app.py    FastAPI: /health, /redact, /restore, /v1/chat/completions
extension/         Chrome extension (Manifest V3)
eval/              dataset generator, handwritten sets, evaluation scripts, results
docs/              design decisions, evidence, extension checklist, report outline
```

**What happens to one message.** `redact()` first escapes token-shaped text the user typed
(so a literal `[PAN_1]` is not "restored" into a real PAN), then finds values this session has
already tokenised (so a restored reply sent back as history gets the same tokens), then runs
the detector. Overlapping spans are resolved by a fixed priority, most specific type first
(a UPI ID beats the phone number inside it). Each value is swapped for its token from the
vault. Logs show only entity types, positions and token names, never values.

See [docs/explainer.md](docs/explainer.md) for a plain-language walk-through (with a talk plan
and likely questions), and [docs/decisions.md](docs/decisions.md) for the reasoning behind
each rule (D1–D10).

## How each recognizer works

Presidio supplies the framework (pattern recognizers, a spaCy NLP pipeline, a context
enhancer). We wrote recognizers for the seven types Presidio lacks (UPI, IFSC, phone, bank account,
driving licence, PIN code, Indian names), replaced its vehicle recognizer, added the formats
its passport and voter recognizers miss, and put guards on three more (Aadhaar, GSTIN, card).
We also added rules Presidio cannot express: **negative cues** and **hard context gates**, both on raw text
(`recognizers/_context.py`). The nearest cue word to a match decides: `a/c no 50100234567890`
is an account, `order no 50100234567890` is not.

| Entity | Source | How it is found | What stops false alarms |
|---|---|---|---|
| `UPI_ID` | ours | `handle@psp`, PSP from a closed list of NPCI handles (`okhdfcbank`, `ybl`, `paytm`, ...) | Unknown PSP or a following domain (`name@gmail.com`, `support@paytm.com`) does not match |
| `IFSC` | ours | 4 letters + `0` + 6 alphanumerics | Known bank code scores 0.85; unknown prefix needs a cue (IFSC, branch, NEFT) |
| `IN_PHONE` | ours | Mobile 6–9 + 9 digits; landlines with STD code; `+91`, `0091`, `0`, `(+91)`, many groupings | Negative cues (`order`, `txn`, `Rs`, `a/c`) drop bare numbers; landlines need a phone cue |
| `BANK_ACCOUNT` | ours | 9–18 digits, also grouped in fours | **Hard gate:** reported only when an account cue (`account`, `a/c`, `acc no`, `khata`) is the nearest cue |
| `IN_DL` | ours | State code + RTO + year + 7-digit serial (Sarathi format) | Valid state/UT code and a year from 1950 to now; DL/licence cues boost |
| `PIN_CODE` | ours | 6 digits starting 1–9, also `560 034` | **Hard gate:** needs an address cue (`pincode`, `road`, a city, a `-nagar`/`-halli` word); `otp`, `upi pin`, `Rs` win when nearer |
| `PERSON` | ours + spaCy | Gazetteer (~400 first names, ~270 surnames) with rules: titles (`Shri`, `Smt`, `Dr`), intros (`my name is`, `mera naam`), suffixes (`ji`, `garu`, `bhai`), postpositions (`Neha ko`); spaCy PERSON spans cleaned at Hinglish words | Ambiguous names (`Kiran`, `Bharat`) need context; spans followed by a festival, place or institution word are dropped; ~1,000 Hinglish and chat words are never names |
| `IN_VEHICLE_REGISTRATION` | ours, replaces Presidio's | `KA 01 AB 1234` with space, dash, dot or none; Delhi category letters; BH series | Valid state code; lower case or short serial needs a vehicle cue (`gaadi`, `RC`, `challan`) |
| `IN_PASSPORT` | ours + Presidio | Presidio's pattern, plus letter + 7 digits with **any** digit (Presidio rejects a 0 first or last) | Our pattern has a hard gate: a passport cue must be nearest |
| `IN_VOTER` | ours + Presidio | Presidio's `ABC1234567`, plus the old state format `KA/04/032/123456` | Valid state code in the old format |
| `IN_AADHAAR` | Presidio, guarded | 12 digits, Verhoeff check digit | Dropped when the nearest cue is `UTR`, `ref`, `txn`, `order`, `invoice` or `PNR` |
| `IN_GSTIN` | Presidio, guarded | Presidio's structure checks plus the GSTN mod-36 check character | Wrong check character needs a GST cue |
| `CREDIT_CARD` | Presidio, guarded | 13–19 digits, Luhn check | Must be grouped like a card (4-4-4-4, Amex 4-6-5) or next to a card cue |
| `IN_PAN`, `EMAIL_ADDRESS`, `IP_ADDRESS` | Presidio | Unchanged | Context boost 0.4 so Presidio's weak, context-only patterns can pass the 0.5 threshold (D1) |

Location, organisation, date and nationality labels are **not** redacted: "flight from Delhi on
5 Jan" stays useful, and those words do not identify a person on their own.

## Setup

```bash
uv venv --python 3.11 && source .venv/bin/activate
uv pip install -e ".[dev]"
python -m spacy download en_core_web_lg
cp .env.example .env          # then put your Groq API key in .env
```

Try the detector from the command line: `python -m desiredact.core "My PAN is ABCPK1234F"`.

## Local server and gateway

```bash
uvicorn desiredact.server.app:app --port 8000
```

| Endpoint | Purpose |
|---|---|
| `GET /health` | status, configured model, whether an API key is set, token labels |
| `POST /redact` | `{session_id, text, entities?, taken?}` → clean text + token list (used by the extension) |
| `POST /restore` | `{session_id, text, expected?}` → text with real values + restore report |
| `POST /v1/chat/completions` | OpenAI-compatible gateway: redact → Groq → restore |

`/redact` and `/restore` work without an API key. CORS allows only `chrome-extension://`
origins and `localhost`. The server never logs request or response bodies, only entity types,
counts and token names.

### Gateway

The gateway accepts a normal OpenAI chat request and:

1. redacts **every** message: system, user, and earlier assistant turns;
2. forwards the request to Groq with `GROQ_MODEL` and `GROQ_API_KEY` from `.env` (the `model`
   the client sends is ignored);
3. restores the reply and returns it in OpenAI format.

Any OpenAI client can use it by pointing `base_url` at it. The client's API key is not used:

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8000/v1", api_key="unused",
                default_headers={"X-Session-Id": "my-session"})
reply = client.chat.completions.create(
    model="ignored",
    messages=[{"role": "user", "content": "My PAN is ABCPK1234F, draft a refund request"}],
)
print(reply.choices[0].message.content)  # real PAN restored locally
```

**Sessions.** The session comes from the `X-Session-Id` header. Without it the server creates
one and returns its id in the `X-Session-Id` response header; send it back on later turns. A
value then keeps the same token for the whole conversation, even when the client sends the
restored history back. Sessions live only in memory and expire after an hour of inactivity.

**Restore report.** Every restored response says which tokens came back (token names only):
`restored` (found and replaced), `missing` (sent but not in the reply) and `unknown`
(token-shaped text the session does not hold, such as an invented `[PAN_9]`). Non-streaming
responses carry it in `X-DesiRedact-Restored` / `-Missing` / `-Unknown` headers and in a
`desiredact` field in the body. Streaming responses carry it in a last chunk with
`choices: []`, just before `data: [DONE]`.

**Streaming.** With `"stream": true`, tokens are restored while the reply streams. A token
split across chunks (`[PA` + `N_1]`) is held back until it is complete.

**Reasoning models.** Groq's gpt-oss models return a `reasoning` field. `REASONING_MODE` in
`.env` decides what happens to it: `drop` (default; also asks Groq not to generate it),
`restore` (real values put back) or `keep` (passed on with the tokens in it).

**Errors.** Without a key, `/v1/chat/completions` returns HTTP 500 with
`code: "missing_api_key"`. If Groq does not know the configured model it returns HTTP 404 with
`code: "model_not_found"`.

### curl

```bash
# Redact (what the extension calls before sending)
curl -s localhost:8000/redact -H 'Content-Type: application/json' -d '{
  "session_id": "demo",
  "text": "My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request"
}'
# {"session_id":"demo","text":"My PAN is [PAN_1] and UPI is [UPI_1], draft a refund request",
#  "entities":[{"entity_type":"IN_PAN","token":"[PAN_1]","start":10,"end":20,...}, ...],
#  "tokens":["[PAN_1]","[UPI_1]"]}

# Optional "taken": the highest number per token type the client has already used in this
# conversation. New values are numbered above it, so a number is never reused after a server
# restart. Known types only, 0-99999; anything else is a 422.
curl -s localhost:8000/redact -H 'Content-Type: application/json' -d '{
  "session_id": "fresh", "text": "Use PAN LMNPK5555Z instead", "taken": {"PAN": 1}
}'
# {"session_id":"fresh","text":"Use PAN [PAN_2] instead", ...}

# Restore (what the extension calls on the reply)
curl -s -i localhost:8000/restore -H 'Content-Type: application/json' -d '{
  "session_id": "demo", "text": "Refund for [PAN_1] via [UPI_1]."
}'
# x-desiredact-restored: [PAN_1],[UPI_1]
# {"session_id":"demo","text":"Refund for ABCPK1234F via ritvik@okhdfcbank.",
#  "restored":["[PAN_1]","[UPI_1]"],"missing":[],"unknown":[]}

# Chat through the gateway (needs GROQ_API_KEY in .env); add "stream": true to stream
curl -s -i localhost:8000/v1/chat/completions \
  -H 'Content-Type: application/json' -H 'X-Session-Id: demo' -d '{
  "messages": [{"role": "user",
    "content": "My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a short refund request"}]
}'
# x-desiredact-restored: [PAN_1],[UPI_1]
# {"choices":[{"message":{"role":"assistant","content":"... PAN ABCPK1234F ... ritvik@okhdfcbank ..."}}],
#  "desiredact":{"session_id":"demo","sent":["[PAN_1]","[UPI_1]"],"restored":[...],"missing":[],"unknown":[]}, ...}
```

Real captures of these calls against Groq are in
[docs/evidence/gateway_demo.md](docs/evidence/gateway_demo.md).

## Browser extension (ChatGPT and Claude)

The extension in `extension/` (Chrome, Manifest V3) protects chatgpt.com and claude.ai. It
needs the local server running, but no API key.

### Load the unpacked extension

1. Start the server: `uvicorn desiredact.server.app:app --port 8000`. Keep it running.
2. In Chrome, open `chrome://extensions` and switch on **Developer mode** (top right).
3. Click **Load unpacked** and choose the `extension/` folder of this repository.
4. Pin DesiRedact (puzzle icon → pin) to see its badge and open its popup.
5. Reload any ChatGPT or Claude tab that was already open.

After changing a file in `extension/`, click the reload icon on the DesiRedact card in
`chrome://extensions`, then reload the chat tab.

### What it does

- **On send** (Enter or the send button) it stops the message, asks the server to redact it,
  and shows a **Check before sending** dialog with the exact text the site will receive.
  **Send redacted** sends that text; **Cancel** (or Escape) sends nothing. A message with
  nothing to redact is sent straight away, with a short note.
- **Replies:** tokens are replaced on screen with your real values, also while the reply is
  streaming. This is display only: the site, its history and its copy button keep the tokens.
  Your own messages keep showing the tokens (what the site received). Text the site lets you
  edit is never changed, so a real value can never end up in the site's draft.
- **Popup:** on/off switch, server status, how many values were redacted in this tab (also on
  the badge), which page parts the extension can find, and how many values are shown.
- **Sessions:** one session per conversation, keyed by the chat's address, so a value keeps
  its token in that chat, in every tab. Token numbers are never reused within a conversation,
  even after a server restart (the extension sends the highest numbers it has seen as
  `taken`). The extension stores only session ids, chat addresses and those numbers (at most
  200 chats), never values or message text. See D10 in [docs/decisions.md](docs/decisions.md).
- **Fails closed:** if the server is down or answers with an error, or the redacted text
  cannot be put into the message box, nothing is sent and a red notice explains why.

| File | Role |
|---|---|
| `manifest.json` | permissions: `storage`, plus `localhost:8000` only |
| `background.js` | service worker; the **only** place that calls the server (the page cannot call localhost itself because of CORS); holds sessions and counts |
| `sites.js` | **all** site-specific CSS selectors, and how to read the chat id from the address |
| `sessions.js` | conversation ↔ session id, highest token numbers, 200-chat cap |
| `tokens.js` | finds token-like text in replies |
| `send.js` | catches the send, shows the preview, writes into the editor, submits |
| `restore.js` | MutationObserver that restores tokens on the page |
| `popup.html/js/css` | the popup |

Chat UIs change often and automated tests cannot log in to them. After loading the extension,
and whenever a site changes, run the manual checklist in
[docs/extension_checklist.md](docs/extension_checklist.md).

## Results

All numbers below come from files in the repository; [docs/evidence/](docs/evidence/README.md)
links each one. Three systems are compared on the same messages:

- **B0:** Presidio with its default recognizers (spaCy `en_core_web_lg` NER + global patterns).
- **B1:** B0 plus Presidio's six Indian recognizers switched on (Aadhaar, PAN, vehicle, voter,
  passport, GSTIN). This is the fair "just use the library" baseline.
- **Ours:** DesiRedact.

**Metrics.** *Typed* precision / recall / F1 count a value as found only if every letter and
digit of it is inside a redaction **with the right label** (micro-averaged over entities).
*Hidden F1* ignores the label: what matters for privacy is that the value did not leave the
machine. *False-redaction rate* is the share of hard-negative messages (no PII at all, but
order ids, OTPs, prices, dates, ordinary e-mail-like text) in which anything was redacted.
Score threshold 0.5 for all systems. Latency is the time DesiRedact adds per request (redact
the prompt + restore the reply, CPU): **about 3 ms mean, 4.4 ms p95**.

The sets are grouped by how much they influenced the rules. Only the last tier is a fair
estimate of performance on new text.

### Tier 1: development data (rules were tuned on these)

| Set | Size | System | Typed P | Typed R | Typed F1 | Hidden F1 | False-redaction rate |
|---|---|---|---:|---:|---:|---:|---:|
| Synthetic, seed 20261208 | 500 msgs, 610 values | B0 | 0.406 | 0.303 | 0.347 | 0.396 | 22.0% |
| | | B1 | 0.542 | 0.533 | 0.537 | 0.580 | 22.0% |
| | | **Ours** | **0.998** | **0.970** | **0.984** | **0.986** | **0.0%** |
| Handwritten v1, first run | 46 msgs, 37 values | B0 | 0.149 | 0.189 | 0.167 | 0.214 | 68.8% |
| | | B1 | 0.310 | 0.486 | 0.379 | 0.413 | 68.8% |
| | | Ours | 0.531 | 0.919 | 0.673 | 0.673 | 37.5% |
| Handwritten v1, after step 6 | same | **Ours** | **1.000** | **1.000** | **1.000** | **1.000** | **0.0%** |

Handwritten v1 was written as a held-out set and run once. Its errors were then used to fix
the rules in step 6, so from then on it is development data. Its *first* run is the more
honest number, and it shows what hand-written chat does to a system tuned on templates:
precision 0.53, and a false redaction in 6 of 16 PII-free messages.

**Live prompts (30 prompts, 77 planted values, Groq `openai/gpt-oss-120b`, temperature 0).**
Each prompt goes through the real gateway; the exact JSON body sent upstream is recorded and
every planted value is searched for in it (ignoring case, spaces, dashes and `+91`).

| | Before step 6 | After step 6 |
|---|---:|---:|
| Values leaked upstream | **5/77** | **1/77** |
| Token preservation, engaged replies (tokens restored / tokens sent) | 57/57 = 100% | 64/64 = 100% |
| Token preservation, all replies | 66/76 = 86.8% | 69/77 = 89.6% |
| Replies: engaged / needs the real value / refused (keyword check) | 24 / 3 / 3 | 25 / 3 / 2 |

The four leaks fixed by step 6 were a voter ID in the old state format, two spaced vehicle
numbers and a `+91` landline. The one left is a lone first name with no name context
("Chandran"). When the model engaged with the task it kept **every** token intact. All
token losses come from refusals and from replies that ask for the real value (see
[Limitations](#limitations)). Evidence: [before](docs/evidence/live_before_step6.md),
[after](eval/results/token_preservation.md).

### Tier 2: partly seen

| Set | Size | System | Typed P | Typed R | Typed F1 | Hidden F1 | False-redaction rate |
|---|---|---|---:|---:|---:|---:|---:|
| Synthetic, seed 777 | 500 msgs, 598 values | B0 | 0.389 | 0.293 | 0.334 | 0.391 | 28.0% |
| | | B1 | 0.533 | 0.537 | 0.535 | 0.583 | 28.7% |
| | | **Ours** | **0.990** | **0.958** | **0.974** | **0.975** | **2.0%** |

Seed 777 was generated after the step-6 rules were written and was not used to tune them.
Its remaining false redactions (12-digit UTR numbers that pass the Aadhaar checksum) then led
to the Aadhaar guard (D9), so it is not fully unseen.¹

### Tier 3: clean held-out (generated or written after all rules were frozen, never tuned on)

| Set | Size | System | Typed P | Typed R | Typed F1 | Hidden F1 | False-redaction rate |
|---|---|---|---:|---:|---:|---:|---:|
| Synthetic, seed 4242 | 500 msgs, 616 values | B0 | 0.431 | 0.291 | 0.347 | 0.414 | 28.0% |
| | | B1 | 0.575 | 0.529 | 0.551 | 0.607 | 28.0% |
| | | **Ours** | **0.986** | **0.933** | **0.959** | **0.961** | **2.0%** |
| Handwritten v2 | 37 msgs, 29 values | B0 | 0.119 | 0.172 | 0.141 | 0.282 | 64.3% |
| | | B1 | 0.269 | 0.483 | 0.346 | 0.440 | 64.3% |
| | | **Ours** | **1.000** | **1.000** | **1.000** | **1.000** | **0.0%** |

**Handwritten v2 is small.** 29 values and 14 PII-free messages cannot show that the true
error rate is zero. By the *rule of three*, when 0 events are seen in *n* trials the 95% upper
bound on the event rate is about 3/*n*. So with 95% confidence:

- recall on text like this is **at least ~90%** (0 misses in 29: 1 − 3/29 ≈ 0.897);
- the false-redaction rate is **at most ~21%** (0 in 14: 3/14 ≈ 0.214).

Seed 4242 is larger but comes from the same templates as the development seed, so it tests
new values and new combinations, not new ways of writing. The two held-out sets are
complementary: one is large and templated, the other is real writing but small.

On seed 4242 the weakest entities are PERSON (F1 0.866: names in Devanagari or Kannada script,
lone first names) and BANK_ACCOUNT (recall 0.829: numbers with no account cue, missed by
design). Recall by language: English 96.7%, Hinglish 97.3%, but only about 54% for messages
with Hindi or Kannada script.

¹ The committed seed 777 report predates D9. Re-running it with the current engine gives
typed F1 0.976 and a false-redaction rate of 1.3%. Every other set reproduces exactly.

**Reproduce:**

```bash
python -m eval.run_eval                                             # seed 20261208
python -m eval.run_eval --data eval/data/synthetic_seed4242.jsonl --out eval/results/seed4242
python -m eval.run_eval --data eval/handwritten_v2.jsonl --out eval/results/handwritten_v2
python -m eval.token_preservation --live                            # live, needs GROQ_API_KEY
```

## Limitations

**Detection**
- **Names in Indian scripts** (Devanagari, Kannada) are not detected. spaCy's English model
  and our Latin-script gazetteer do not cover them.
- **Lone first names in uncovered contexts** ("Book a cab for X", "X receive karega") are
  missed when X is not in the gazetteer. This caused the one remaining live leak.
- **Context-gated types miss values without a cue, by design.** A bank account with no
  account word nearby, or a PIN code with no address word, is not redacted. Without the gate,
  every order id and OTP would be. Within one conversation, session recall catches a value
  again once it has been redacted with its cue.
- **Over-redaction** of place and company names that look like names (`Shivaji Maharaj`,
  `Ashok Leyland`), and of 12-digit numbers with no cue that happen to pass the Aadhaar
  checksum (one random number in ten does).
- **Formats we do not cover:** for example a PAN written with spaces (`ABCPK 1234 F`).

**Usefulness of the reply**
- **The LLM may refuse or ask for the real value**, even though it only saw tokens: in the
  live run, 2 of 30 replies refused and 3 asked for the actual data. Tokens can also break
  structured output: in one reply the model used the tokens as Python variable names, so the
  restored code was invalid.
- **The token reveals the type.** The LLM learns that the user has a PAN, not which one.

**Browser mode**
- Restore is display only: the site's copy button and stored history keep the tokens.
- Editing an earlier message is not intercepted, and files and images are not checked.
- Site selectors break when chat UIs change; `extension/sites.js` is the one place to fix them.

**Gateway**
- `tool_calls` arguments and the message `name` field are passed through without redaction.

**Evaluation**
- All data is synthetic. The handwritten sets were written by the project author, not
  collected from real users.
- The live test is 30 prompts on one model at temperature 0. Reply classes in the after-step-6
  run come from a keyword check; the before-step-6 run was reviewed by hand.

DesiRedact reduces what leaves the machine. It is not a guarantee, and not a legal
compliance tool.

## Tests

```bash
pytest
```

Every recognizer has unit tests with positives, near-misses and hard negatives. The server
tests mock Groq, so they need no key and no network. `pytest` also runs the extension's
JavaScript unit tests (`tests/js/`, via `node --test`) when Node 18+ is installed.
