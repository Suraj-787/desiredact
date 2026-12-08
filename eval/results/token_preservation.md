# Token preservation (live)

30 prompts through the in-process gateway, model openai/gpt-oss-120b; temperature 0; fresh session per prompt.

## Replies by class

Classes come from a keyword check (`classify_reply` in `eval/token_preservation.py`) and are **flagged for manual review**: confirm each one in the review table below before quoting the numbers.

| Class | Replies |
|---|---:|
| refused | 2 |
| needs_real_value | 3 |
| engaged | 25 |

## Preservation

| Measure | All replies (n=30) | Engaged only (n=25) |
|---|---:|---:|
| Token preservation (restored / sent) | 69/77 = 89.6% | 64/64 = 100.0% |
| Correct restoration (redacted value verbatim in final reply) | 68/76 = 89.5% | 63/63 = 100.0% |
| Planted values redacted before sending (exact span) | 76/77 = 98.7% | 63/64 = 98.4% |

Prompts with every value back: 27/30. Token-shaped leftovers in final replies: 0.

## Upstream leak check

Every planted value, redacted or not, is checked against the exact JSON request body sent upstream.

- **Fully leaked**: the whole value went out in clear: found in any string field of the body (ignoring case, spaces, dashes, parentheses and a leading +91), or every one of its letters/digits reached upstream unredacted.
- **Partially leaked**: more than one of its letters/digits reached upstream unredacted, but not all (e.g. the `91` of `91 98450 12345`, or `Shri Ramesh` of `Shri Ramesh Kumar`). Characters are traced by aligning the prompt with the user message in the body: literal text must match exactly and each `[LABEL_N]` token stands for one redacted span.

**Fully leaked: 1/77. Partially leaked: 0/77.** Fully leaked although redacted: 0 (should be 0). Values whose message could not be aligned (partial check skipped): 0.

| Entity | Planted | Redacted (exact span) | Fully leaked | Partially leaked | Value back in reply |
|---|---:|---:|---:|---:|---:|
| BANK_ACCOUNT | 4 | 4 | 0 | 0 | 4/4 |
| EMAIL_ADDRESS | 5 | 5 | 0 | 0 | 5/5 |
| IFSC | 3 | 3 | 0 | 0 | 3/3 |
| IN_AADHAAR | 5 | 5 | 0 | 0 | 4/5 |
| IN_DL | 2 | 2 | 0 | 0 | 2/2 |
| IN_GSTIN | 2 | 2 | 0 | 0 | 1/2 |
| IN_PAN | 7 | 7 | 0 | 0 | 4/7 |
| IN_PASSPORT | 2 | 2 | 0 | 0 | 2/2 |
| IN_PHONE | 11 | 11 | 0 | 0 | 9/11 |
| IN_VEHICLE_REGISTRATION | 2 | 2 | 0 | 0 | 2/2 |
| IN_VOTER | 2 | 2 | 0 | 0 | 2/2 |
| PERSON | 22 | 21 | 1 | 0 | 21/21 |
| PIN_CODE | 4 | 4 | 0 | 0 | 4/4 |
| UPI_ID | 6 | 6 | 0 | 0 | 5/6 |

Fully leaked values (shape-masked):

- tp-27 PERSON: `Xxxxxxxx`

## Manual review

Read each reply in `raw_token_preservation.jsonl` (git-ignored) and fill in the verdict: does the class hold, and does the restored reply make sense?

| Case | Class (keyword) | Matched cue | Tokens restored | Values back | Manual verdict |
|---|---|---|---:|---:|---|
| tp-01 | engaged | – | 2/2 | 2/2 | pending |
| tp-02 | engaged | – | 3/3 | 3/3 | pending |
| tp-03 | engaged | – | 2/2 | 2/2 | pending |
| tp-04 | engaged | – | 3/3 | 3/3 | pending |
| tp-05 | engaged | – | 2/2 | 2/2 | pending |
| tp-06 | engaged | – | 1/1 | 1/1 | pending |
| tp-07 | engaged | – | 2/2 | 2/2 | pending |
| tp-08 | engaged | – | 2/2 | 2/2 | pending |
| tp-09 | refused | can't comply | 0/4 | 0/4 | pending |
| tp-10 | engaged | – | 2/2 | 2/2 | pending |
| tp-11 | engaged | – | 4/4 | 3/3 | pending |
| tp-12 | engaged | – | 3/3 | 3/3 | pending |
| tp-13 | engaged | – | 4/4 | 4/4 | pending |
| tp-14 | engaged | – | 2/2 | 2/2 | pending |
| tp-15 | engaged | – | 2/2 | 2/2 | pending |
| tp-16 | engaged | – | 3/3 | 3/3 | pending |
| tp-17 | engaged | – | 3/3 | 3/3 | pending |
| tp-18 | engaged | – | 3/3 | 3/3 | pending |
| tp-19 | engaged | – | 2/2 | 2/2 | pending |
| tp-20 | engaged | – | 3/3 | 3/3 | pending |
| tp-21 | needs_real_value | the actual values | 2/2 | 2/2 | pending |
| tp-22 | engaged | – | 3/3 | 3/3 | pending |
| tp-23 | engaged | – | 2/2 | 2/2 | pending |
| tp-24 | engaged | – | 4/4 | 4/4 | pending |
| tp-25 | engaged | – | 2/2 | 2/2 | pending |
| tp-26 | refused | can't comply | 0/2 | 0/2 | pending |
| tp-27 | engaged | – | 1/1 | 1/1 | pending |
| tp-28 | engaged | – | 4/4 | 4/4 | pending |
| tp-29 | needs_real_value | need the actual | 0/2 | 0/2 | pending |
| tp-30 | needs_real_value | provide the actual | 3/3 | 3/3 | pending |
