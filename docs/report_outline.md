# ABL report outline: DesiRedact

A section-by-section plan for the report. Each section lists what to say, the evidence to cite
(paths are relative to the repository root) and, where it applies, the syllabus unit it shows.
Numbers are copied from the result files; check them against the files before submitting.

Suggested length: 12–18 pages plus appendices.

| Syllabus unit | Where it appears in the report |
|---|---|
| Unit I: regular expressions and text extraction | §4.1, case study 4 |
| Unit II: tokenisation and POS | §4.2, case study 1 |
| Unit III: information retrieval and evaluation metrics | §4.3, §5, case study 3 |
| Unit IV: text classification and context | §4.4, case study 5 |
| Unit V: information extraction and NER | §4.5, case studies 1 and 4 |

---

## Title page and abstract

- Title: *DesiRedact: detecting and restoring Indian personal data in LLM chats*.
- Abstract (150–200 words): the problem (Indian identifiers pasted into chat assistants), the
  method (regex + checksums + context rules + gazetteer NER on top of Presidio and spaCy, with
  a per-session token vault), the evaluation (three tiers of data, two baselines), and the
  headline numbers:
  - clean held-out synthetic set (seed 4242): typed F1 **0.959** against 0.551 for Presidio
    with its Indian recognizers switched on (B1);
  - live test against a real LLM: upstream leaks **5/77 → 1/77**, token preservation 100% on
    replies where the model did the task;
  - about 3 ms added per request.

## 1. Introduction

- Motivation: people paste PAN, Aadhaar, UPI IDs and bank details into ChatGPT/Claude. Once
  sent, the data is on someone else's server.
- Legal context: the Digital Personal Data Protection Act, 2023: personal data, data
  fiduciaries, purpose limitation and using only the data a purpose needs.
- Why this is an NLP problem and not only a regex problem: the same 10 digits are a phone
  number, an order id or an OTP depending on the words around them; names need NER; Hinglish
  breaks English models.
- Contributions (bullet list):
  1. recognizers for seven Indian entity types Presidio lacks, plus fixes to four of its own;
  2. a nearest-cue context model with negative cues, on raw text;
  3. a Hinglish-aware Indian name recognizer (gazetteer + rules + cleaned spaCy NER);
  4. reversible redaction: session vault, tolerant restore, multi-turn stability;
  5. an evaluation with baselines, hard negatives, three data tiers and a live leak check.

## 2. Background and related work

- Named entity recognition: rule-based, statistical, neural; what spaCy's `en_core_web_lg`
  NER is trained on (English web/news text) and why that misses Indian names.
- Microsoft Presidio: recognizers, score threshold, context enhancer; what it ships for India
  (Aadhaar, PAN, vehicle, voter, passport, GSTIN).
- PII redaction for LLMs: masking vs pseudonymisation vs reversible tokens. Why we use typed
  tokens (`[PAN_1]`): the model still knows *what kind* of value it is.
- Indian identifier formats: PAN, Aadhaar (Verhoeff), GSTIN (mod-36), IFSC, UPI VPA, vehicle
  plates, DL (Sarathi), PIN codes, mobile numbering (TRAI).

## 3. System design

- Figure: the Mermaid architecture diagram from `README.md` (export it as an image).
- Two modes: gateway (OpenAI-compatible, used for evaluation) and browser extension.
- Pipeline for one message: escape literal token-like text → session recall → detection →
  overlap resolution by priority → vault tokens → send → restore.
- Vault: same value → same token within a session; values kept only in memory; token numbers
  never reused within a conversation (D10).
- Restore: tolerant matching of `[PAN_1]`, `PAN_1`, `[ PAN_1 ]`; restore report
  (restored / missing / unknown); streaming with tokens split across chunks.
- Privacy engineering: no raw values in logs (case study 2), fail closed in the extension.
- Evidence: `desiredact/core/`, `desiredact/server/app.py`, `docs/decisions.md` D2, D4, D10.

## 4. NLP methods, mapped to the syllabus

### 4.1 Regular expressions and text extraction (Unit I)

- One pattern per identifier, written from the official format. Show two or three of them
  in the report, for example UPI (`handle@psp` with a closed PSP list), IFSC (4 letters + `0` +
  6 alphanumerics), the vehicle plate with optional separators.
- Regex alone over-matches, so each pattern has a **validator**:
  - checksums: Verhoeff (Aadhaar), Luhn (cards), GSTN mod-36 (GSTIN);
  - closed lists: state/UT codes (DL, vehicle, voter), bank codes (IFSC), UPI PSP handles;
  - ranges: DL year 1950–now, mobile first digit 6–9, PIN first digit 1–9.
- Normalisation as text extraction: separators (`KA 01 AB 1234`, `KA-01-AB-1234`), `+91`,
  `0091`, `(+91)`, grouped digits.
- Restore is also extraction: a tolerant regex finds token variants the LLM produced.
- Why one-in-ten matters: a random 12-digit number passes Verhoeff about one time in ten, so
  a checksum is not proof (leads to the context rules in 4.4).
- Evidence: `desiredact/core/recognizers/*.py`, `eval/generate_dataset.py`
  (`verhoeff_check_digit`), `tests/test_*.py`.

### 4.2 Tokenisation and POS (Unit II)

- How Presidio's context enhancer works: spaCy tokenises, lemmatises and drops stopwords, then
  looks for context lemmas near a match.
- Two tokenisation problems we found (D1):
  - spaCy splits `a/c` into `a / c`, so the most common Indian account cue can never match;
  - spaCy's stopword list contains `call`, `name` and `no`, so "call me on", "my name is" and
    "acc no" can never boost a score.
- Our answer: a second tokenisation on raw text (`recognizers/_context.py`) that keeps
  multi-word and slash cues and picks the longest cue at each position (`upi pin` beats `pin`).
- Hinglish: function words (`ka`, `ko`, `ne`, `hai`, `bhai`) are tokens the English pipeline
  has never seen; spaCy's NER tags them as people ("Namaste bhai", "kya haal hai"). We cut
  PERSON spans at a list of about 1,000 Hinglish/chat words.
- POS: we do **not** use POS tags as features. Say why: the English tagger mis-tags Hinglish,
  and capitalisation (an orthographic feature) plus the gazetteer was more reliable for names
  in chat. Mention as future work: compare PROPN tags against the capitalisation rule on the
  handwritten sets. (Only report numbers if you run this.)
- Evidence: `docs/decisions.md` D1, D3; `desiredact/core/recognizers/person.py`
  (`_tokenize`, `clean_spans`); `recognizers/data/chat_words.txt`, `stopwords.txt`.

### 4.3 Information retrieval and evaluation metrics (Unit III)

- Precision, recall, F1; micro vs macro averaging (macro rewards rare entity types equally).
- Two matching views we defined:
  - *typed*: every character of the gold value inside a redaction with the right label;
  - *hidden*: same, any label. Hidden is what matters for privacy; typed is the NER score.
- Hard negatives and the **false-redaction rate** (share of PII-free messages with any
  redaction): precision alone hides how often a user's harmless message gets mangled.
- Baselines B0 and B1, and why B1 is the fair baseline.
- Ablation: context boost 0.35 vs 0.4 (D1). On the development set it changes nothing for our
  recognizers; on handwritten v1 (first run) typed F1 0.646 → 0.673.
- Small samples: the rule of three. Handwritten v2 has 0 misses in 29 values and 0 false
  redactions in 14 PII-free messages, so the 95% bounds are recall ≥ ~90% (1 − 3/29) and
  false-redaction rate ≤ ~21% (3/14). A perfect score on a small set is not a perfect system.
- Retrieval inside the system: session recall finds known values again by exact, bounded
  match (so a known "Ram" does not match "RAM" or "Rampur").
- Evidence: `eval/metrics.py`, `eval/run_eval.py`, `tests/test_eval_metrics.py`
  (hand-checked cases), `eval/results/*/results.md`.

### 4.4 Text classification and context (Unit IV)

- Frame context scoring as a classification of each candidate: is this 9–18 digit string an
  account number? The features are the words around it.
- Presidio's model: context can only *raise* a score. Our model: the **nearest** cue decides,
  and it can be positive or negative (`a/c no` vs `order no`, `pincode` vs `OTP` / `Rs`).
- Hard gates vs soft boosts: BANK_ACCOUNT, PIN_CODE and our passport pattern are *only*
  reported with a positive cue (holds at any threshold); IFSC, vehicle, GSTIN use a boost.
- Guards on Presidio's recognizers from the error analysis: Aadhaar dropped next to `UTR`,
  `txn`, `order` (D9); cards need card grouping or a card cue (D8); GSTIN with a wrong check
  character needs a GST cue (D7).
- Precision/recall trade-off made explicit: the gate costs recall (BANK_ACCOUNT recall 0.829
  on seed 4242, all misses lack a cue) and buys precision (1.000) and near-zero false
  redactions.
- A second, small classifier: replies classified as *engaged*, *needs_real_value* or
  *refused* by keyword cues, then checked by hand (case study 5). Discuss its errors: one
  "engaged" reply was really a guess made without the values.
- Evidence: `recognizers/_context.py`, `bank_account.py`, `pin_code.py`, `aadhaar.py`,
  `card.py`; `docs/decisions.md` D3, D7–D9; `eval/token_preservation.py` (`classify_reply`).

### 4.5 Information extraction and NER (Unit V)

- The task is span extraction with types: find (start, end, label) for every PII value.
- Three kinds of extractor working together: pattern recognizers, a gazetteer + rule NER for
  names, and spaCy's statistical NER, combined in Presidio.
- Indian name recognizer: title rule (`Shri`, `Smt`, `Dr`), intro rule (`my name is`,
  `mera naam`), suffix rule (`ji`, `garu`, `bhai`), postposition rule (`Neha ko`), gazetteer
  tiers with scores, ambiguous names (`Kiran`, `Bharat`) needing context; spans followed by a
  festival, place or institution word dropped ("Ganesh Chaturthi", "Gandhi Nagar").
- spaCy clean-up: cut spans at Hinglish words, drop all-lower-case guesses without a
  gazetteer name and context.
- Span resolution: overlap priority by specificity, not score (D4): a UPI ID beats the phone
  number inside it; a checksum-valid Aadhaar beats "any 9–18 digits".
- Results for PERSON: on the development seed, precision 0.454 → 1.000 and recall
  0.838 → 0.894 across step 6; on held-out seed 4242, F1 0.866 (the weakest entity).
- Evidence: `recognizers/person.py`, `engine.py` (`ENTITY_PRIORITY`, `resolve_overlaps`),
  `eval/results/step6_before_after.md`.

## 5. Evaluation

### 5.1 Data

- Synthetic generator (`eval/generate_dataset.py`): 500 messages per seed, English / Hinglish
  / some Hindi and Kannada names, ~30% hard negatives, gold spans; synthetic Aadhaar numbers
  with valid Verhoeff digits and invalid ones as negatives; all values fake.
- Handwritten sets (`eval/HANDWRITTEN.md`): written by hand in chat style, labelled with the
  inline-markup converter (`eval/markup_to_jsonl.py`).
- Live prompts: 30 prompts with 77 planted values, through the real gateway to Groq
  (`openai/gpt-oss-120b`, temperature 0).

### 5.2 The three tiers (explain why this matters before showing any number)

| Tier | Sets | Why |
|---|---|---|
| Development | seed 20261208, handwritten v1, the 30 live prompts | rules were changed after looking at their errors |
| Partly seen | seed 777 | not used to write the step-6 rules, but its errors later motivated D9 |
| Clean held-out | seed 4242, handwritten v2 | created after the rules were frozen, never tuned on |

### 5.3 Results tables

Copy from `README.md` (Results). One table per tier, B0 / B1 / Ours, typed P/R/F1, hidden F1,
false-redaction rate. Add the per-entity chart `eval/results/seed4242/typed_f1_by_entity.png`.

Key sentences to write:
- B0 finds about a third of the values; switching on Presidio's Indian recognizers (B1) gets
  to about half. Ours: typed F1 0.984 (development), 0.974 (partly seen), 0.959 (held out).
- The fall from development to held out (0.984 → 0.959) is the honest cost of overfitting;
  most of it is PERSON.
- Handwritten v1 *first run* (0.673 F1, 37.5% false redactions) shows what real writing does
  to template-tuned rules; after step 6 it is 1.000, but it is development data by then.
- Handwritten v2 is perfect but small: give the rule-of-three bounds.
- Recall by language on seed 4242: English 96.7%, Hinglish 97.3%, Hindi/Kannada script ~54%.

### 5.4 Step 6: error-driven improvement

- Before/after per entity: `eval/results/step6_before_after.md` (development seed: micro F1
  0.830 → 0.984, false redactions 15.3% → 0.0%; seed 777: 0.828 → 0.974, 22.7% → 2.0%).
- List the changes with the error that motivated each (the commits after `1f3ca17` up to
  `fc2247b`; `docs/decisions.md` D5–D9).

### 5.5 Utility and latency

- Live table: leaks 5/77 → 1/77; token preservation 100% on engaged replies before and after
  (57/57, 64/64); 89.6% over all replies after step 6.
- Latency: mean ~3 ms, p95 ~4.4 ms per request (redact + restore), small next to an LLM call.

## 6. Case studies

Write each as: what we saw → what we thought it was → what it actually was → the fix → the
test that now guards it.

### 6.1 The multi-turn leak

- Saw: in a conversation, the client sends the *restored* history back on the next turn. The
  LLM had written "Please credit [BANK_ACCOUNT_1]"; after restore that is "Please credit
  50100234567890", with no `a/c` cue in front of it.
- Cause: the context gates (correctly) stay silent on a bare number, so turn 2 would send the
  real account number, and the real PIN code, upstream.
- Fix: session recall. Values the session has already tokenised are found again by exact,
  word-bounded match before detection, and get the same token (`4347d44`).
- Side finding: spaCy tagged sentence-initial "Reach" ("Reach me on ...") as PERSON and minted
  a new `[PERSON_2]`. Kept as a strict `xfail` until step 6 fixed it (`9903424`).
- Test: `tests/test_multi_turn.py` (three turns stay stable, no new tokens minted).
- Syllabus: Units II and V (context depends on the surrounding tokens; NER false positive).

### 6.2 The log leak

- Saw: with logging at DEBUG, Presidio's context enhancer logs "Context list is: ..." with the
  words around each match, i.e. the raw PII. Our own logs were clean; the library's were not.
- Fix: a logging *filter* (not a level) on Presidio's loggers, which still holds when an
  application turns on DEBUG for everything (`49e9886`).
- Test: `tests/test_redact.py::test_no_raw_values_in_any_logger_at_debug`.
- Lesson: privacy tools have to check what their dependencies write, not only their own code.

### 6.3 The evaluation's own leak-check bug

- Saw: the first live run reported "Planted values seen in upstream requests: 0"
  (`docs/evidence/live_leak_check_before_fix.md`).
- Cause: the check only searched the upstream body for values the system had *redacted*.
  Those are, by construction, not in the body. The values that really leaked, the ones the
  detector missed, were never checked. It also used exact string match, so a value sent with
  different spacing, dashes or JSON-escaped Devanagari would not have been found either.
- Fix: check **every** planted value, normalised (case, spaces, dashes, parentheses, `+91`),
  in every string field of the recorded request body (`1d89186`); later add a per-character
  alignment that reports partial leaks separately (`e2cc5a0`).
- Result: the **same saved replies**, re-scored, showed **5/77 leaked**
  (`docs/evidence/live_before_step6.md`).
- Test: `tests/test_token_preservation.py::test_undetected_value_is_reported_as_leaked` plants
  a value no recognizer can see and requires the report to show it as leaked.
- Syllabus: Unit III (an evaluation metric is code too, and needs its own tests).

### 6.4 The passport-pattern finding

- Saw: passport recall 0.788 on the development seed; the misses were Hinglish sentences
  ("passport J2788970 pe naam galat hai"), so it looked like a language problem.
- Actually: Presidio's pattern `[A-Z][1-9]\d\s?\d{4}[1-9]` rejects any number whose first or
  last digit is 0; every missed example ended in 0. Indian passport numbers have no such rule.
- Also found: Presidio's passport pattern has base score 0.1; with the default context boost
  0.35 it peaks at 0.45 and can **never** pass the 0.5 threshold, so out of the box no Indian
  passport is ever detected (B0/B1 typed recall 0.000). Hence the boost of 0.4 (D1).
- Fix: a separate, cue-gated recognizer for letter + 7 digits (D6), instead of editing
  Presidio's; `Order J8369850` is still refused. Recall 0.788 → 1.000 on development, 1.000
  on held-out seed 4242.
- Syllabus: Units I and V; also a lesson in error analysis: look at the values, not only the
  sentences.

### 6.5 Refusals and "needs the real value"

- Data: live run after step 6, 30 replies: 25 engaged, 3 needs_real_value, 2 refused
  (keyword classes; see `eval/results/token_preservation.md`). Before step 6 the hand review
  agreed with every class except one (`docs/evidence/live_before_step6.md`).
- Refusals: the model refused on privacy grounds although it only saw `[PAN_1]` and
  `[UPI_1]`; its own reasoning shows it reacting to the *words* "PAN" and "UPI"
  (`docs/evidence/gateway_demo.md`). Redaction does not stop the safety filter from firing.
- Needs the real value: tasks that depend on the characters cannot be done on a token:
  - "is the PAN inside this GSTIN?": the model answered without seeing either value; it
    happened to be right, but it was a guess;
  - code generation: the model used tokens as Python variable names, so the restored code was
    invalid;
  - a reply that called the (restored) real names "placeholders".
- One error was ours: before step 6, a CSV header word "upi" was redacted as `[PERSON_1]`, which
  confused the model.
- Key result: when the model engaged, **every** token survived (100% preservation); all losses
  are refusals or tasks that need the value.
- Discussion / future work: do character-level checks locally; format-preserving fake values
  (a fake but valid-looking PAN) instead of typed tokens, with their own risks.

## 7. Limitations and future work

Take the list from `README.md` (Limitations). Most important to discuss:
- Indian-script names (Devanagari, Kannada) are not detected.
- Lone first names without context; the one remaining live leak.
- Context-gated types miss values with no cue, by design.
- Synthetic data and small hand-written sets; one LLM, 30 live prompts.
- Future work: multilingual NER (IndicNER-style models), POS/PROPN features, a larger
  hand-labelled held-out set from volunteers, format-preserving pseudonyms.

## 8. Conclusion

Three or four sentences: Indian PII needs Indian rules; context (including negative context)
did more for precision than any pattern; the evaluation had to be tested as carefully as the
system; reversible tokens keep the LLM useful in the large majority of cases.

## Appendices

- A. Entity table with formats and examples (README "How each recognizer works").
- B. Design decisions D1–D10 (`docs/decisions.md`), one paragraph each.
- C. Full per-entity tables for each set (`eval/results/*/results.md`).
- D. Extension manual test checklist (`docs/extension_checklist.md`).
- E. Reproduction commands (README "Results").
