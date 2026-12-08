# Design decisions

Each entry gives the decision, why it was made, and how the evaluation (step 4/6) should test it.

## D1. Context boost = 0.4 (Presidio default 0.35)

**Decision.** `CONTEXT_BOOST = 0.4` in `desiredact/core/engine.py`, used as the
`context_similarity_factor` of Presidio's `LemmaContextAwareEnhancer`. The score threshold stays
at 0.5.

**Why.** Presidio's Indian recognizers are enabled unchanged (CLAUDE.md: do not rewrite them),
and several of their patterns start at a base score of 0.1. With the default boost of 0.35, such a
pattern peaks at 0.1 + 0.35 = 0.45 *even when the right context word is next to it*. It can never
pass the 0.5 threshold, so the context words Presidio ships for it are useless. With 0.4 it reaches
exactly 0.5 and passes **only** when context is present. Patterns whose outcome changes
(presidio-analyzer 2.2.366):

| Recognizer / pattern                 | Base | + 0.35 | + 0.40 |
|--------------------------------------|-----:|-------:|-------:|
| `InPassportRecognizer` PASSPORT      | 0.10 | 0.45 ✗ | 0.50 ✓ |
| `InPanRecognizer` PAN (Medium)       | 0.10 | 0.45 ✗ | 0.50 ✓ |
| `InGstinRecognizer` GSTIN (Low)      | 0.10 | 0.45 ✗ | 0.50 ✓ |
| `IpRecognizer` IPv6_unspecified      | 0.10 | 0.45 ✗ | 0.50 ✓ |

Every other pattern passes or fails the same way under both values. The 0.01 "very weak" patterns
stay below the threshold under both: the enhancer floors a boosted score at 0.4, and 0.41 < 0.5.
In practice IN_PASSPORT is the one that matters: with 0.35 no Indian passport number is ever
detected.
(Since D6, passport numbers next to a passport cue are also found by our own cue-gated recognizer,
which does not depend on the boost. The boost still decides Presidio's weak PAN and GSTIN
patterns.)

**Alternatives rejected.**
- *Lower the threshold to 0.45.* This changes every recognizer at once, not only the ones with
  context.
- *Edit or subclass the built-ins to raise their base score.* CLAUDE.md says to use them unchanged.
  A higher base score would also let them fire without context.

**Our recognizers do not depend on this value.** Their base scores are 0.6 or more, and where
context is required it is a hard rule inside the recognizer (D3). The only exception is PERSON's
0.3 tier (ambiguous first names), which passes with either boost (0.65 / 0.7).
`tests/test_engine.py::test_context_boost_does_not_change_our_recognizers` checks this.

**Risks.**
- 0.1 + 0.4 lands *exactly* on the threshold, so any upstream change to these base scores flips
  the outcome. `test_context_boost_decides_weak_builtin_patterns` pins the current behaviour.
- The weak patterns now fire on any matching shape near a context word. For example, "PAN" next to
  a 10-character coupon code becomes IN_PAN.

**How to evaluate.** `analyze(text, context_boost=0.35)` vs `analyze(text, context_boost=0.4)`.
Report per-entity P/R/F1 for both. Expected: recall on IN_PASSPORT (and weak-pattern PAN/GSTIN)
rises with 0.4, and precision may fall slightly on IN_PAN / IN_PASSPORT. Keep 0.4 only if the F1
gain outweighs the precision loss.

**Limitation found while implementing.** The enhancer only looks at `nlp_artifacts.keywords`.
Those are lemmas of non-stopword tokens, and spaCy lists `call`, `name` and `no` as stopwords, so
those cue words can never boost a score. spaCy also splits `a/c` into `a / c`. This is why the
context rules in D3 run on raw text.

## D2. Explicit allow-list of redacted entities

**Decision.** `REDACT_ENTITIES` in `engine.py`: our six custom entities, the six Indian built-ins,
and EMAIL_ADDRESS, PERSON, CREDIT_CARD and IP_ADDRESS. Recognizers that produce nothing on the list
are not loaded. `analyze()` raises if asked for anything else.

**Why.** ORGANIZATION, LOCATION, DATE_TIME and NRP are what make a prompt useful ("flight from
Delhi on 5 Jan"), and they are not personal data on their own. The US/UK/IBAN recognizers fire on
Indian numbers by accident. Presidio's generic PHONE_NUMBER is replaced by IN_PHONE.

## D3. Context *gates* on raw text for BANK_ACCOUNT, PIN_CODE, landlines and bare mobiles

**Decision.** `recognizers/_context.py` finds the cue word *nearest* to a match: first in the
words before it, then in the words after it within the same clause. It returns positive, negative
or none, and the longest phrase wins at a given position (`upi pin` beats `pin`).
- BANK_ACCOUNT and PIN_CODE are reported only when the nearest cue is positive.
- A bare or 0-prefixed mobile number is dropped when the nearest cue is negative (`order`,
  `invoice`, `txn`, `a/c`, `Rs`, ...).
- A landline needs a positive cue.

**Why.** Presidio's context can only raise a score; it has no negative cues. It also cannot match
`a/c` or stopword cues (D1). A gate also holds at any score threshold, which matters because
CLAUDE.md requires that BANK_ACCOUNT and PIN_CODE never match without context.

## D4. Overlap priority

**Decision.** `ENTITY_PRIORITY` in `engine.py`, most specific first: UPI_ID, EMAIL_ADDRESS,
IN_GSTIN, IN_AADHAAR, CREDIT_CARD, IFSC, IN_DL, IN_VEHICLE_REGISTRATION, IN_PAN, IN_PASSPORT,
IN_VOTER, IP_ADDRESS, IN_PHONE, BANK_ACCOUNT, PIN_CODE, PERSON. Same-type overlaps are merged
first (union of the spans, highest score).

**Why.** Score is not comparable across recognizers: spaCy gives every PERSON 0.85. The narrower
shape is the better explanation of a span. A checksum-validated Aadhaar beats "any 9–18 digits",
and a UPI handle `9876543210@ybl` is a UPI id even though it contains a phone number.

## D5. Our own IN_VEHICLE_REGISTRATION recognizer replaces Presidio's

**Decision.** `recognizers/vehicle.py` replaces Presidio's `InVehicleRegistrationRecognizer` in our
engine. The B1 baseline in the evaluation still uses Presidio's, so the gain is measured.

**Why.** This is the one exception to "use the built-ins unchanged", and the eval showed why it
is needed. Presidio's patterns only match the compact form (`KA01AB1234`). In chat, plates are
written the way they are painted, with spaces or dashes (`KA 01 AB 1234`). Those were never
detected: 0.32 recall on the synthetic set, all misses spaced, dashed or BH-series. Its validator
also returns "keep" for an unknown state code, so `QQ01AB1234` passed the threshold. Fixing that
needs new patterns and a new validator, so a wrapper would not have been enough.

**What ours accepts.** A valid state / UT code (the same list as IN_DL), RTO 1–2 digits, a
1–3-letter series (Delhi plates may add a category letter: `DL 3C AB 1234`), and a non-zero
serial. Separators can be space, dash or dot. Bharat series: `YY BH NNNN XX`, year 21 or later.
Upper case with a 4-digit serial scores 0.85 when written with separators and 0.7 when compact.
Lower case or a 1–3-digit serial scores 0.3, so it needs a vehicle context word (gaadi, car,
bike, plate, RC, challan ...).

## D6. A cue-gated IN_PASSPORT recognizer next to Presidio's

**Decision.** `recognizers/passport.py` adds letter + 7 digits, reported only when a passport cue
is the nearest cue (same gate as D3). Presidio's `InPassportRecognizer` stays as it is.

**Why.** On the synthetic set, the passport misses looked like a Hinglish problem ("passport
J2788970 pe naam ... galat hai"). They were not. Presidio's pattern
`[A-Z][1-9]\d\s?\d{4}[1-9]` rejects any number whose first or last digit is 0, and every missed
example ended in 0. Indian passport numbers have no such rule. Making the pattern looser in
Presidio's own recognizer would mean editing it. Its 0.1 base score plus the context boost lands
exactly on 0.5 (D1), so a second pattern there would have no safety margin. A separate recognizer
with a hard cue gate adds only the missing numbers and still refuses `Order J8369850`.

## D7. GSTIN check character

**Decision.** Our engine runs `InGstinChecksumRecognizer`, a subclass of Presidio's GSTIN recognizer.
Its patterns and structure checks are unchanged; it adds the GSTN mod-36 check character. If the
check character is right, the result keeps Presidio's score (1.0). If it is wrong, the score drops
to 0.4, so the GSTIN is only redacted when a GST cue is next to it.

**Why.** Presidio accepts any character in position 15, so any 15-character code with the
GSTIN structure passes. A wrong check character without a cue is most likely some other code. A
wrong check character *next to* "GSTIN" is most likely a typo. Its middle ten characters are
still a real PAN, so dropping it outright would leak that PAN. The check catches every
single-character substitution (`tests/test_gstin.py`).

## D8. CREDIT_CARD needs card grouping or a card cue

**Decision.** Our engine runs `GuardedCreditCardRecognizer`, a subclass of Presidio's
`CreditCardRecognizer` with the same pattern and Luhn check. A match is kept if:
- it is grouped like a printed card (4-4-4-4 or Amex 4-6-5, one separator throughout) and no
  negative cue is nearest, or
- a card cue (card, credit, debit, visa, rupay ...) is the nearest cue.

**Why.** One random digit string in ten passes Luhn. Indian order ids, tracking numbers and
account numbers are 13–19 digits, so Presidio redacted them as cards (synthetic set: `My order
1086…` was a CREDIT_CARD false alarm). Real card numbers in chat are either printed in groups or
named as a card. A Luhn-valid number next to an account cue now goes to BANK_ACCOUNT instead.

## D9. IN_AADHAAR drops numbers next to a transaction cue

**Decision.** Our engine runs `InAadhaarCueGuardRecognizer`, a subclass of Presidio's
`InAadhaarRecognizer` with the same patterns, context words and Verhoeff check. A match is dropped
when the nearest cue (the D3 rule) is a transaction or document cue: `UTR`, `ref`, `txn`,
`transaction id`, `order`, `invoice`, `PNR`. Aadhaar cues (`aadhaar`, `aadhar`, `uid` ...) are
positive, so a nearer Aadhaar cue keeps the match. With no cue, nothing changes.

**Why.** One random 12-digit number in ten passes the Verhoeff check. UPI/IMPS UTR numbers and
bank reference numbers are exactly 12 digits, and order and invoice ids often are. Presidio
redacted these as Aadhaar. The guard only removes matches, so Aadhaar recall can drop only when
a transaction cue is nearer to the number than any Aadhaar cue.

## D10. One session per conversation; token numbers are never reused

**Decision.** The extension keys its session by the chat's address (`chatgpt:<id>`,
`claude:<id>`, read with `conversationPath` in `extension/sites.js`) instead of by tab. A chat
with no address yet (a new chat) uses the tab's session; once the site gives it an address
within 60 s of a send, the conversation adopts that session. For each conversation the
extension keeps the highest token number per type it has seen and sends it to `/redact` as
`taken`; the server's vault numbers new values above it. The extension stores only session ids,
chat addresses and these numbers (at most 200 conversations, least recently used dropped). The
server checks `taken` (known types only, integers 0–99999, at most one entry per type) and still
keeps values in memory only.

**Why.** Restore is display only, so old replies keep their tokens in the site's history. With
per-tab sessions, and with the vault cleared by a server restart or an hour idle, numbering
started again at `[PAN_1]`. A new PAN could then take `[PAN_1]`, and every old reply in the
same chat would show the new PAN in place of the old one: a wrong value shown as if it were
right. Keying by conversation also means the same chat in two tabs agrees on its tokens, and
two different chats never share a value. Persisting values was rejected: no raw value may be
written to disk. The cost is that tokens from before a restart stay tokens on screen.

**Addition (found in manual testing).** A chat used before this change, or dropped by the
200-chat cap, has no stored numbers, so its first new value took `[PAN_1]` again. At send time
the extension now also reads the token numbers shown in the open chat (your own messages always
show the tokens the site received) and raises `taken` to cover them. Only numbers leave the
page. Labels are filtered against `token_labels` from `/health`, because the server rejects
unknown labels and an LLM reply can contain token-shaped text such as `WIDGET_7`.

**Test.** `tests/test_taken.py`: reservation never lowers counters; bad `taken` is a 422;
after a fresh `VaultStore` with `taken={"PAN": 1}` a new PAN becomes `[PAN_2]` and `[PAN_1]` is
reported unknown, not restored. `tests/js/sessions.test.js`: adoption, two tabs sharing one
chat's session, separate chats never sharing one, the 200-chat cap, and that the stored state
holds no values; `raise` keeps known labels and sane numbers only. `tests/js/tokens.test.js`:
`highestNumbers` reads the numbers from token variants and skips non-tokens. The checklist (section L) repeats these on the real sites.
