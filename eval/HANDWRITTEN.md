# Hand-written held-out set

About 50 messages you write yourself, in the style of real chats. The synthetic set comes from
templates, so a system can do well on it simply by learning those templates. This set checks
whether the results still hold on text that no template produced.

**Held out means:**
- Never use it for tuning. Do not look at its errors while you change recognizers in step 6.
- Never copy its messages into unit tests or into `generate_dataset.py`.
- Run it once, after the step-6 changes are frozen, and report the numbers next to the synthetic
  ones. If you run it again after a further change, say so in the report.

## Writing the messages

1. Copy `eval/handwritten_template.jsonl` to `eval/handwritten.jsonl` and delete the four
   example lines (or keep them: they are synthetic).
2. Write about 35 messages that contain PII and about 15 hard negatives, mixing English and
   Hinglish. Write the way people really type, and include what the generator does not produce:
   typos ("aadhar", "pan no."), WhatsApp forwards, multi-line pasted forms, values in quotes or
   brackets, a number split over two lines, nicknames, surnames on their own ("Sharma ji").
3. **Make every value up.** Never use your own or anyone's real Aadhaar, PAN, phone number or
   account number. To get an Aadhaar-shaped number with a valid check digit:

   ```bash
   python -c "from eval.generate_dataset import verhoeff_check_digit as v; b='73914062518'; print(b + v(b))"
   ```

   Change the 11 digits `b` (first digit 2–9) for each new number.

## Labelling

Each line holds one message. You only need to write `text` and, for each entity, its `label` and
`text`. The tool fills in the character offsets for you:

```json
{"id": "hw-0005", "kind": "positive", "lang": "hinglish", "text": "mera UPI ritu.s@ybl hai", "entities": [{"label": "UPI_ID", "text": "ritu.s@ybl"}]}
```

If the same value appears twice in a message, add `"occurrence": 2` to the entity for the second
one. Then run:

```bash
python -m eval.gold fill  eval/handwritten.jsonl   # adds start/end, then checks
python -m eval.gold check eval/handwritten.jsonl   # checks only
```

Labels: `PERSON IN_PHONE EMAIL_ADDRESS UPI_ID IN_AADHAAR IN_PAN IN_PASSPORT IN_VOTER IN_GSTIN
IN_VEHICLE_REGISTRATION IN_DL IFSC BANK_ACCOUNT PIN_CODE`.

Span rules (the synthetic set uses the same ones):
- **PERSON:** the name without a title (`Mr.`, `Smt.`, `Dr.`) or `ji`. Initials belong to the
  name (`K. Manjunath`). A first name alone or a surname alone still counts as a name.
- **IN_PHONE:** the whole number, including `+91`, `91` or the leading `0`. Toll-free and
  customer-care numbers are not personal, so they are not labelled.
- **UPI_ID / EMAIL_ADDRESS:** the whole `handle@domain`. Role addresses such as
  `support@company.in` are still `EMAIL_ADDRESS`.
- **PIN_CODE:** only the 6 digits (or `560 034`), not the rest of the address.
- **BANK_ACCOUNT:** the digits, including spaces inside the number.
- Do not include trailing punctuation in a span.
- `kind` is `hard_negative` only when the message has no PII other than e-mail addresses. List
  the look-alikes under `negatives` (`type` is free text) if you want them in the error analysis.

## Running

```bash
python -m eval.run_eval --data eval/handwritten.jsonl --out eval/results/handwritten
```
