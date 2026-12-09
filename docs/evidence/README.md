# Evidence

Raw outputs behind the numbers in the main README. Every value in them is synthetic.

## Live runs: what really went to the LLM

| File | What it shows |
|---|---|
| [gateway_demo.md](gateway_demo.md) | Terminal captures of the gateway against Groq (`openai/gpt-oss-120b`): a normal and a streamed reply with PAN and UPI restored; a **refusal** although the model only saw `[PAN_1]` and `[UPI_1]`; and the model's own reasoning quoting the tokens, which shows what it actually received. |
| [live_leak_check_before_fix.md](live_leak_check_before_fix.md) | 30 live prompts before step 6, scored by the **first** leak check. It reports 0 values seen upstream. That 0 was wrong (case study: the evaluation's own bug). |
| [live_before_step6.md](live_before_step6.md) | The **same** replies re-scored with the fixed leak check: **5/77 values leaked**. Includes the hand review of all 30 replies. |
| [../../eval/results/token_preservation.md](../../eval/results/token_preservation.md) | 30 live prompts after step 6: **1/77 leaked**, token preservation 64/64 = 100% on engaged replies. |

## Detection evaluation (offline, gold spans)

| Set | Tier | Report |
|---|---|---|
| Synthetic, seed 20261208 | development | [eval/results/results.md](../../eval/results/results.md) |
| Synthetic, seed 20261208, before vs after step 6 | development | [eval/results/step6_before_after.md](../../eval/results/step6_before_after.md) |
| Handwritten v1, first run | development (held out at the time) | [eval/results/handwritten/results.md](../../eval/results/handwritten/results.md) |
| Handwritten v1, after step 6 | development | [eval/results/handwritten_after/results.md](../../eval/results/handwritten_after/results.md) |
| Synthetic, seed 777 | partly seen | [eval/results/seed777/results.md](../../eval/results/seed777/results.md) |
| Synthetic, seed 4242 | clean held-out | [eval/results/seed4242/results.md](../../eval/results/seed4242/results.md) |
| Handwritten v2 | clean held-out | [eval/results/handwritten_v2/results.md](../../eval/results/handwritten_v2/results.md) |

Each `results.md` has per-entity precision / recall / F1 for B0, B1 and Ours, the misses
(shape-masked) and the false redactions. Raw replies and predictions (`raw_*`) are git-ignored.

## Design decisions

[../decisions.md](../decisions.md) explains each rule (D1–D10) and what the evaluation showed
about it.
