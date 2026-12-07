# DesiRedact: Indian PII shield for LLM chats

DesiRedact removes Indian personal data (PAN, Aadhaar, UPI IDs, IFSC, phone numbers, bank
accounts, names, ...) from prompts on your machine before they reach an LLM. When the reply
comes back, it puts the real values back in.

```
You type:      My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request
LLM receives:  My PAN is [PAN_1] and UPI is [UPI_1], draft a refund request
You see:       the reply, with ABCPK1234F and ritvik@okhdfcbank restored
```

All examples use synthetic values.

## Setup

```bash
uv venv --python 3.11 && source .venv/bin/activate
uv pip install -e ".[dev]"
python -m spacy download en_core_web_lg
cp .env.example .env          # then put your Groq API key in .env
```

Try the detector from the command line: `python -m desiredact.core "My PAN is ABCPK1234F"`.

## Local server (gateway)

```bash
uvicorn desiredact.server.app:app --port 8000
```

| Endpoint | Purpose |
|---|---|
| `GET /health` | status, configured model, whether an API key is set |
| `POST /redact` | `{session_id, text, entities?}` → clean text + token list (used by the extension) |
| `POST /restore` | `{session_id, text, expected?}` → text with real values + restore report |
| `POST /v1/chat/completions` | OpenAI-compatible gateway: redact → Groq → restore |

### Gateway

The gateway accepts a normal OpenAI chat request. It does the following:

1. It redacts **every** message: system, user, and earlier assistant turns.
2. It forwards the request to Groq, using `GROQ_MODEL` and `GROQ_API_KEY` from `.env`. The
   `model` the client sends is ignored.
3. It restores the reply and returns it in OpenAI format.

**Sessions.** The session comes from the `X-Session-Id` header. Without that header the server
creates a new session and returns its id in the `X-Session-Id` response header. Send the id
back on later turns. A value then keeps the same token for the whole conversation, even when the
client sends the restored history back. Sessions live only in memory and expire after an hour of
inactivity.

**Restore report.** Every response that restores text reports which tokens came back. It holds
token names only, never values:

- `restored`: tokens found in the reply and replaced with their values
- `missing`: tokens that were sent but did not appear in the reply
- `unknown`: token-shaped text the session does not hold, for example an invented `[PAN_9]`

Where the report appears:

- **Non-streaming:** in the `X-DesiRedact-Restored`, `-Missing` and `-Unknown` headers, and in a
  `desiredact` field in the JSON body. The body field also lists the tokens that were `sent`.
- **Streaming:** headers are sent before the reply exists, so the report comes in the last
  chunk: one with `choices: []` and a `desiredact` field, just before `data: [DONE]`.

**Streaming.** With `"stream": true`, tokens are restored while the reply streams. A token split
across chunks (`[PA` + `N_1]`) is held back until it is complete. Whatever is still held when the
stream ends is flushed.

**Reasoning models.** Groq's gpt-oss models return a `reasoning` field next to `content`.
`REASONING_MODE` in `.env` decides what happens to it, in normal and streamed responses:

- `drop` (default): the field is removed. For gpt-oss models the gateway also sends
  `include_reasoning: false`, so Groq does not generate it.
- `restore`: real values are put back, as in `content`.
- `keep`: the field is passed on as received, with the tokens still in it.

The restore report covers `content` only.

**Privacy.** The server never logs request or response bodies, only entity types, counts and
token names. CORS allows only `chrome-extension://` origins and `localhost`.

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

# Restore (what the extension calls on the reply)
curl -s -i localhost:8000/restore -H 'Content-Type: application/json' -d '{
  "session_id": "demo", "text": "Refund for [PAN_1] via [UPI_1]."
}'
# x-desiredact-restored: [PAN_1],[UPI_1]
# {"session_id":"demo","text":"Refund for ABCPK1234F via ritvik@okhdfcbank.",
#  "restored":["[PAN_1]","[UPI_1]"],"missing":[],"unknown":[]}

# Chat through the gateway (needs GROQ_API_KEY in .env)
curl -s -i localhost:8000/v1/chat/completions \
  -H 'Content-Type: application/json' -H 'X-Session-Id: demo' -d '{
  "messages": [{"role": "user",
    "content": "My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a short refund request"}]
}'
# x-session-id: demo
# x-desiredact-restored: [PAN_1],[UPI_1]
# {"choices":[{"message":{"role":"assistant","content":"... PAN ABCPK1234F ... ritvik@okhdfcbank ..."}}],
#  "desiredact":{"session_id":"demo","sent":["[PAN_1]","[UPI_1]"],"restored":[...],"missing":[],"unknown":[]}, ...}

# Same, streamed
curl -s -N localhost:8000/v1/chat/completions \
  -H 'Content-Type: application/json' -H 'X-Session-Id: demo' -d '{
  "stream": true,
  "messages": [{"role": "user", "content": "Repeat my PAN ABCPK1234F back to me"}]
}'
# data: {"choices":[{"index":0,"delta":{"content":"Your PAN is "}, ...}]}
# data: {"choices":[{"index":0,"delta":{"content":"ABCPK1234F"}, ...}]}
# ...
# data: {"choices":[],"desiredact":{"session_id":"demo","sent":["[PAN_1]"],"restored":["[PAN_1]"],...}}
# data: [DONE]
```

Without a key, `/v1/chat/completions` returns HTTP 500 with
`{"error": {"code": "missing_api_key", "message": "GROQ_API_KEY is not set. Copy .env.example to .env, ..."}}`.
`/redact` and `/restore` work without a key. If Groq does not know the configured model, the
gateway returns HTTP 404 with `code: "model_not_found"` and a message asking you to set
`GROQ_MODEL` in `.env`.

Any OpenAI client can use the gateway by pointing `base_url` at it. The client's own API key is
not used, so any placeholder works:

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

**Not handled yet:** `tool_calls` arguments and the message `name` field are passed through
without redaction.

## Tests

```bash
pytest
```

The server tests mock Groq, so they need no key and no network.
