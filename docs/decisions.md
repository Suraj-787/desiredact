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
