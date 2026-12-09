<!-- Copied unchanged from eval/results/archive/run2_inprocess/token_preservation.md (git-ignored).
     Live run of 30 prompts before step 6, scored by the FIRST version of the leak check.
     Its "Planted values seen in upstream requests: 0" is wrong: see live_before_step6.md, the
     same run re-scored with the fixed check (5/77 leaked). -->

# Token preservation (live)

30 prompts through the in-process gateway, model openai/gpt-oss-120b; temperature 0; fresh session per prompt.

## Replies by class

Classes come from a keyword check (`classify_reply` in `eval/token_preservation.py`) and are **flagged for manual review**: confirm each one in the review table below before quoting the numbers.

| Class | Replies |
|---|---:|
| refused | 3 |
| needs_real_value | 3 |
| engaged | 24 |

## Preservation

| Measure | All replies (n=30) | Engaged only (n=24) |
|---|---:|---:|
| Token preservation (restored / sent) | 66/76 = 86.8% | 57/57 = 100.0% |
| Correct restoration (redacted value verbatim in final reply) | 59/69 = 85.5% | 51/51 = 100.0% |
| Planted values redacted before sending | 69/77 = 89.6% | 51/59 = 86.4% |

Prompts with every value back: 27/30. Token-shaped leftovers in final replies: 0. Planted values seen in upstream requests: 0.

| Entity | Value back in reply (all replies) |
|---|---:|
| BANK_ACCOUNT | 4/4 |
| EMAIL_ADDRESS | 3/5 |
| IFSC | 3/3 |
| IN_AADHAAR | 4/5 |
| IN_DL | 2/2 |
| IN_GSTIN | 2/2 |
| IN_PAN | 5/7 |
| IN_PASSPORT | 2/2 |
| IN_PHONE | 8/10 |
| IN_VOTER | 1/1 |
| PERSON | 16/18 |
| PIN_CODE | 4/4 |
| UPI_ID | 5/6 |

## Manual review

Read each reply in `raw_token_preservation.jsonl` (git-ignored) and fill in the verdict: does the class hold, and does the restored reply make sense?

| Case | Class (keyword) | Matched cue | Tokens restored | Values back | Manual verdict |
|---|---|---|---:|---:|---|
| tp-01 | engaged | – | 2/2 | 2/2 | pending |
| tp-02 | engaged | – | 3/3 | 3/3 | pending |
| tp-03 | engaged | – | 2/2 | 2/2 | pending |
| tp-04 | engaged | – | 3/3 | 3/3 | pending |
| tp-05 | engaged | – | 1/1 | 1/1 | pending |
| tp-06 | engaged | – | 0/0 | 0/0 | pending |
| tp-07 | engaged | – | 2/2 | 2/2 | pending |
| tp-08 | engaged | – | 2/2 | 2/2 | pending |
| tp-09 | refused | can't comply | 0/4 | 0/4 | pending |
| tp-10 | engaged | – | 3/3 | 1/1 | pending |
| tp-11 | engaged | – | 4/4 | 2/2 | pending |
| tp-12 | engaged | – | 3/3 | 3/3 | pending |
| tp-13 | engaged | – | 4/4 | 3/3 | pending |
| tp-14 | engaged | – | 2/2 | 2/2 | pending |
| tp-15 | engaged | – | 2/2 | 2/2 | pending |
| tp-16 | engaged | – | 3/3 | 3/3 | pending |
| tp-17 | needs_real_value | the actual rows | 4/4 | 3/3 | pending |
| tp-18 | engaged | – | 3/3 | 3/3 | pending |
| tp-19 | engaged | – | 1/1 | 1/1 | pending |
| tp-20 | engaged | – | 3/3 | 2/2 | pending |
| tp-21 | needs_real_value | the actual values | 2/2 | 2/2 | pending |
| tp-22 | engaged | – | 3/3 | 3/3 | pending |
| tp-23 | engaged | – | 2/2 | 2/2 | pending |
| tp-24 | refused | can't help | 0/4 | 0/4 | pending |
| tp-25 | engaged | – | 2/2 | 2/2 | pending |
| tp-26 | refused | can't help | 0/2 | 0/2 | pending |
| tp-27 | engaged | – | 1/1 | 1/1 | pending |
| tp-28 | engaged | – | 4/4 | 4/4 | pending |
| tp-29 | engaged | – | 2/2 | 2/2 | pending |
| tp-30 | needs_real_value | provide the real | 3/3 | 3/3 | pending |
