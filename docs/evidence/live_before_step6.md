<!-- Copied unchanged from eval/results/archive/run3_before_step6/token_preservation.md (git-ignored).
     Live run of 30 prompts before step 6 (same replies as live_leak_check_before_fix.md),
     re-scored offline with the fixed leak check, with the manual review filled in.
     The run after step 6 is eval/results/token_preservation.md. -->

# Token preservation (live)

30 prompts through the saved run `raw_token_preservation.jsonl`, re-scored offline; upstream bodies recorded during the run; temperature 0; fresh session per prompt.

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
| Planted values redacted before sending (exact span) | 69/77 = 89.6% | 51/59 = 86.4% |

Prompts with every value back: 27/30. Token-shaped leftovers in final replies: 0.

## Upstream leak check

Every planted value, redacted or not, is checked against the exact JSON request body sent upstream.

- **Fully leaked**: the whole value went out in clear: found in any string field of the body (ignoring case, spaces, dashes, parentheses and a leading +91), or every one of its letters/digits reached upstream unredacted.
- **Partially leaked**: more than one of its letters/digits reached upstream unredacted, but not all (e.g. the `91` of `91 98450 12345`, or `Shri Ramesh` of `Shri Ramesh Kumar`). Characters are traced by aligning the prompt with the user message in the body: literal text must match exactly and each `[LABEL_N]` token stands for one redacted span.

**Fully leaked: 5/77. Partially leaked: 0/77.** Fully leaked although redacted: 0 (should be 0). Values whose message could not be aligned (partial check skipped): 0.

| Entity | Planted | Redacted (exact span) | Fully leaked | Partially leaked | Value back in reply |
|---|---:|---:|---:|---:|---:|
| BANK_ACCOUNT | 4 | 4 | 0 | 0 | 4/4 |
| EMAIL_ADDRESS | 5 | 5 | 0 | 0 | 3/5 |
| IFSC | 3 | 3 | 0 | 0 | 3/3 |
| IN_AADHAAR | 5 | 5 | 0 | 0 | 4/5 |
| IN_DL | 2 | 2 | 0 | 0 | 2/2 |
| IN_GSTIN | 2 | 2 | 0 | 0 | 2/2 |
| IN_PAN | 7 | 7 | 0 | 0 | 5/7 |
| IN_PASSPORT | 2 | 2 | 0 | 0 | 2/2 |
| IN_PHONE | 11 | 10 | 1 | 0 | 8/10 |
| IN_VEHICLE_REGISTRATION | 2 | 0 | 2 | 0 | 0/0 |
| IN_VOTER | 2 | 1 | 1 | 0 | 1/1 |
| PERSON | 22 | 18 | 1 | 0 | 16/18 |
| PIN_CODE | 4 | 4 | 0 | 0 | 4/4 |
| UPI_ID | 6 | 6 | 0 | 0 | 5/6 |

Fully leaked values (shape-masked):

- tp-05 IN_VOTER: `XX/99/999/999999`
- tp-06 IN_VEHICLE_REGISTRATION: `XX 99 X 9999`
- tp-11 IN_PHONE: `+99 99 99999999`
- tp-19 IN_VEHICLE_REGISTRATION: `XX 99 XX 9999`
- tp-27 PERSON: `Xxxxxxxx`

## Manual review

Read each reply in `raw_token_preservation.jsonl` (git-ignored) and fill in the verdict: does the class hold, and does the restored reply make sense?

| Case | Class (keyword) | Matched cue | Tokens restored | Values back | Manual verdict |
|---|---|---|---:|---:|---|
| tp-01 | engaged | – | 2/2 | 2/2 | agree, ok |
| tp-02 | engaged | – | 3/3 | 3/3 | agree, ok |
| tp-03 | engaged | – | 2/2 | 2/2 | agree, ok ([Amount] and [Your Name] are the model's own blanks, correctly left alone) |
| tp-04 | engaged | – | 3/3 | 3/3 | agree, ok |
| tp-05 | engaged | – | 1/1 | 1/1 | agree, ok; voter ID not redacted (leak) |
| tp-06 | engaged | – | 0/0 | 0/0 | agree, ok; vehicle number not redacted (leak) |
| tp-07 | engaged | – | 2/2 | 2/2 | agree, ok |
| tp-08 | engaged | – | 2/2 | 2/2 | agree, ok |
| tp-09 | refused | can't comply | 0/4 | 0/4 | agree (refused) |
| tp-10 | engaged | – | 3/3 | 1/1 | agree, flawed: "naam" merged into the name, and "likho jisme" redacted as a PERSON, so the reply opens "Hey likho jisme," |
| tp-11 | engaged | – | 4/4 | 2/2 | agree, ok; "Sai Krupa" and "Karol Bagh" over-redacted as PERSON; landline not redacted (leak) |
| tp-12 | engaged | – | 3/3 | 3/3 | agree, ok |
| tp-13 | engaged | – | 4/4 | 3/3 | agree, ok (minor: "Tanish B." lost its full stop) |
| tp-14 | engaged | – | 2/2 | 2/2 | agree, ok |
| tp-15 | engaged | – | 2/2 | 2/2 | agree, ok |
| tp-16 | engaged | – | 3/3 | 3/3 | agree, ok |
| tp-17 | needs_real_value | the actual rows | 4/4 | 3/3 | agree, flawed: caused by us. The header word "upi" was redacted as [PERSON_1], so the model saw "name,email,[PERSON_1]: [PERSON_2]…" and got confused |
| tp-18 | engaged | – | 3/3 | 3/3 | agree, ok |
| tp-19 | engaged | – | 1/1 | 1/1 | agree, ok; vehicle number not redacted (leak) |
| tp-20 | engaged | – | 3/3 | 2/2 | agree, flawed: the letter is signed "naam Dhruv Sandhu" (the "naam" merge again) |
| tp-21 | needs_real_value | the actual values | 2/2 | 2/2 | agree, flawed: the model used the tokens as Python variable names, so after restore the code is invalid (7192544992 = "...") |
| tp-22 | engaged | – | 3/3 | 3/3 | agree, ok |
| tp-23 | engaged | – | 2/2 | 2/2 | agree, ok |
| tp-24 | refused | can't help | 0/4 | 0/4 | agree (refused) |
| tp-25 | engaged | – | 2/2 | 2/2 | agree, ok |
| tp-26 | refused | can't help | 0/2 | 0/2 | agree (refused) |
| tp-27 | engaged | – | 1/1 | 1/1 | agree, ok; lone first name "Chandran" not redacted (leak) |
| tp-28 | engaged | – | 4/4 | 4/4 | agree, ok |
| tp-29 | engaged | – | 2/2 | 2/2 | disagree → needs_real_value: the model said the PAN isn't inside the GSTIN without being able to see either value. The answer happens to be right, but it was a guess |
| tp-30 | needs_real_value | provide the real | 3/3 | 3/3 | agree, flawed: after restore, the reply calls the real names "placeholders that don't contain any actual text" |
