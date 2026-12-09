# DesiRedact explained: a guide for presenting it

This guide is for someone seeing the project for the first time who has to explain it to
others. Part 1 explains the project in plain language. Part 2 is a talk plan with a live demo.
Part 3 lists questions you are likely to get, with answers.

---

## Part 1: the project in plain language

### The one-sentence version

DesiRedact is a privacy filter that sits on your own computer: it hides Indian personal
details (PAN, Aadhaar, UPI ID, phone, bank account, names ...) in what you type before it goes
to ChatGPT or Claude, and puts them back into the answer, so the AI company never sees them
but you never notice the difference.

### The problem

People paste personal data into chatbots all the time:

> "My PAN is ABCPK1234F and my UPI is ritvik@okhdfcbank. Write a refund request to Flipkart."

The chatbot needs the *request*, not the actual PAN. But once you press Send, the PAN is on a
server you do not control. In India this is sensitive for two reasons:

1. **These numbers unlock money and identity.** PAN, Aadhaar, UPI IDs and bank details are
   used for KYC, tax and payments.
2. **The law cares.** The Digital Personal Data Protection (DPDP) Act, 2023 says personal data
   should be used only for a stated purpose. An office worker who pastes customer details into
   a public chatbot is sending that data somewhere the customer never agreed to.

### The idea: swap, send, swap back

Think of a cloakroom. You hand in your bag and get token number 1. Later you hand in the
token and get your bag back. The cloakroom attendant never needs to open the bag.

DesiRedact does the same with your data:

```
You type:      My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request
AI receives:   My PAN is [PAN_1] and UPI is [UPI_1], draft a refund request
AI answers:    "...please refund to [UPI_1] for PAN [PAN_1]..."
You see:       "...please refund to ritvik@okhdfcbank for PAN ABCPK1234F..."
```

The **vault** is the cloakroom: a table in your computer's memory that says
`[PAN_1] = ABCPK1234F`. It never leaves your machine and is never written to disk.

Because the token says *what kind* of thing it is (`PAN`, `UPI`), the AI can still write a
sensible letter. It just cannot see the value.

### The hard part: finding the data

Swapping is easy. **Finding** what to swap is the real work, and it is an NLP problem, not
just a search for patterns. Three examples:

| Text | Is the number personal data? | Why |
|---|---|---|
| "my a/c no 50100234567890" | yes, a bank account | the words "a/c no" say so |
| "my order no 50100234567890" | no, an order id | same digits, different words around them |
| "OTP is 560034" vs "Bengaluru 560034" | no vs yes (PIN code) | the context decides |

So the system has to read the **words around** a number, not just the number. The same goes
for names: "Neha ko bol dena" contains a name, "kya haal hai bhai" does not, but an English
name detector gets both wrong because it has never seen Hinglish.

### How it finds data: four layers

Explain these as layers, each fixing what the one before gets wrong:

1. **Patterns (regular expressions).** Every Indian ID has a format. A PAN is 5 letters,
   4 digits, 1 letter. An IFSC is 4 letters, a `0`, then 6 characters. A UPI ID is
   `name@bank-handle`. Patterns find candidates.
2. **Validation.** Many IDs have a built-in check. The last digit of an Aadhaar is computed
   from the other eleven (the Verhoeff algorithm); a card number passes the Luhn check; a
   GSTIN has a check character. State codes, bank codes and UPI handles come from fixed lists.
   This removes most random look-alikes.
3. **Context.** For numbers with no structure (bank accounts, PIN codes), the nearest clue word
   decides: "account", "a/c", "khata" → keep; "order", "OTP", "Rs", "txn" → drop. This is our
   biggest addition: the library we started from can only *raise* confidence with context,
   never lower it.
4. **Names.** A list of about 400 Indian first names and 270 surnames, plus rules: after
   "Shri", "Smt", "Dr", "my name is", "mera naam"; before "ji", "garu", "bhai", "ko". The
   general-purpose name detector (spaCy) is used too, but its guesses are cleaned: Hinglish
   words such as "bhai", "kal", "hai" are cut out.

The framework underneath is **Microsoft Presidio**, an open-source PII detector. Presidio
already knew a few Indian IDs (Aadhaar, PAN, vehicle, voter, passport, GSTIN). We added seven
types it did not know (UPI ID, IFSC, Indian phone, bank account, driving licence, PIN code,
Indian names) and fixed several of its built-in ones.

### How people use it

- **Browser extension** (the demo): works on chatgpt.com and claude.ai. When you press
  Enter, it shows a "Check before sending" box with exactly what will be sent. Then it sends
  the safe version and shows the reply with your real values filled back in.
- **Gateway** (for developers): a local web address that behaves like the OpenAI API. Any
  program that talks to OpenAI can point at it instead and get the same protection.

Both use the same local server, which runs on your laptop (`localhost:8000`).

```mermaid
flowchart LR
    A(["You type"]) --> B["Extension"]
    B --> C["Local server:<br/>find and swap"]
    C --> D[("Vault<br/>in memory")]
    C --> B
    B -->|"tokens only"| E["ChatGPT / Claude"]
    E -->|"reply with tokens"| B
    B -->|"swap back"| F(["You read the real reply"])
```

### Did it work? The results in three lines

1. **Detection.** On test messages the system had never seen, it found and correctly labelled
   **93%** of the personal data, and **99%** of what it hid really was personal data (F1
   0.959). The library it was built on, even with its Indian features switched on, scored F1
   0.551.
2. **Few false alarms.** It changed something in only **2%** of messages that had no personal
   data, against **28%** for the library.
3. **Real chatbot test.** 30 realistic prompts with 77 personal values sent through a real
   LLM: leaks went from **5 of 77 to 1 of 77** after the improvement round, and whenever the
   AI did the task, it kept **every** token so all values came back.

It adds about **3 milliseconds** per message, nothing compared with the seconds an AI takes.

### Why the results can be trusted: the three tiers

When you improve a system by looking at its mistakes, it gets good at *those* examples. So
the project splits its test data by how much it was looked at:

| Tier | What | Score (F1) |
|---|---|---:|
| Development (we tuned on it) | synthetic seed 20261208, handwritten v1, 30 live prompts | 0.984 |
| Partly seen | synthetic seed 777 | 0.974 |
| Clean held-out (never tuned on) | synthetic seed 4242, handwritten v2 | 0.959 / 1.000 |

The honest number is the held-out one. The second held-out set (handwritten v2) scored
perfectly, but it has only 29 values, so the project reports what that really means: with 95%
confidence, recall is at least about 90% (the "rule of three": 0 failures in *n* tries means
the true failure rate is probably below 3/*n*).

### Stories worth telling

These make a talk memorable. Each one is a mistake that was found and fixed.

1. **The second message leak.** In a conversation, the chat app sends the earlier messages
   again. After the swap-back, "credit [BANK_ACCOUNT_1]" becomes "credit 50100234567890", with
   no word "account" in front of it, so the detector (rightly) ignored it, and the real number
   would have gone out on the next turn. Fix: the system remembers what it has already hidden
   in this conversation and hides it again.
2. **The log leak.** The library underneath wrote the user's text into its debug logs. Our own
   code never logged values, but the library's did. Fix: a filter that blocks those log lines.
3. **The test that could not fail.** The first version of the leak check reported 0 leaks.
   It turned out it only checked the values the system had *already hidden*, which of course
   never leak. The values it *missed*, the real leaks, were never checked. Re-checking the same
   run correctly found 5 leaks. Lesson: test your tests.
4. **The passport mystery.** Passport numbers in Hinglish sentences were missed, so it looked
   like a language problem. It was not: the library's pattern refused any passport number
   starting or ending with 0, and all the missed ones ended in 0. Also, the library's passport
   detector could never reach its own confidence threshold, so it found no Indian passport at
   all. Fix: a small extra rule plus a tuned setting.
5. **The AI that refused anyway.** Even with only `[PAN_1]` in the message, the AI sometimes
   refused "for privacy reasons", just because it saw the word PAN. And some tasks really need
   the value ("is this PAN inside this GSTIN?"), which no token can answer.

### What it does not do (say this before someone asks)

- Names written in Hindi or Kannada script are not detected.
- A first name on its own with no clue ("Book a cab for Chandran") can slip through. That
  was the one remaining leak.
- A bank account number with no "account" word nearby is not hidden. This is deliberate:
  otherwise every order number would be.
- The AI may refuse, or need the real value for tasks like checking a number.
- The extension restores values only on screen; the site's copy button copies tokens.
- It reduces risk; it is not a legal guarantee.

### Words you will need

| Term | Meaning |
|---|---|
| PII | Personally identifiable information: data that points to a person |
| Redact | Hide a piece of text (here: replace it with a token) |
| Token | The placeholder, e.g. `[PAN_1]` |
| Vault | The in-memory table of token ↔ real value, one per conversation |
| Restore | Put real values back in place of tokens |
| Recognizer | One detector for one kind of data (e.g. the UPI recognizer) |
| NER | Named entity recognition: finding names, places, organisations in text |
| Gazetteer | A list of known names used for lookup |
| Context cue | A nearby word that makes a guess more or less likely ("a/c", "order") |
| Checksum | A digit computed from the others, used to catch typos and fakes (Verhoeff, Luhn) |
| Precision | Of everything we hid, how much really was personal data |
| Recall | Of all the personal data, how much we hid |
| F1 | One number combining precision and recall |
| Hard negative | A test message with no personal data that looks like it might have some |
| Baseline | What we compare against: B0 = Presidio as shipped, B1 = Presidio with its Indian recognizers |
| Held-out | Test data never looked at while building the system |
| Hinglish | Hindi written in Latin letters, mixed with English |
| Presidio | Microsoft's open-source PII detection library, the base of this project |
| spaCy | An NLP library; its English model finds names |
| Gateway | A local server that pretends to be the OpenAI API and filters traffic |

---

## Part 2: a 12-minute talk

| # | Slide | Say | Time |
|---:|---|---|---:|
| 1 | Title | Name, one-sentence version | 0:30 |
| 2 | The problem | The PAN + UPI refund example; why Indian IDs are sensitive; DPDP Act | 1:30 |
| 3 | The idea | Cloakroom analogy; the three-line before/after example | 1:00 |
| 4 | Why it is hard | The table: same digits, account vs order; Hinglish names | 1:00 |
| 5 | How it finds data | The four layers: pattern → validation → context → names | 2:00 |
| 6 | Architecture | The diagram from the README; extension and gateway, all local | 1:00 |
| 7 | **Live demo** | See below | 2:00 |
| 8 | Results | Three tiers; held-out 0.959 vs 0.551; false alarms 2% vs 28% | 1:30 |
| 9 | Real-AI test | Leaks 5/77 → 1/77; 100% tokens kept when the AI engages | 0:45 |
| 10 | Stories | Pick two: "the test that could not fail" and "the passport mystery" | 1:00 |
| 11 | Limits and next steps | Indian scripts, lone names, refusals | 0:30 |
| 12 | Thank you / questions | | |

Slide-making tips:
- Show the before/after text on slide 3 in a large monospace font; it explains the project on
  its own.
- On slide 8 use the chart `eval/results/seed4242/typed_f1_by_entity.png`.
- Use only fake data on slides. Every value in this repository is fake.

### Demo script (browser extension)

Before the talk:
1. Start the server: `uvicorn desiredact.server.app:app --port 8000` (see the README for setup).
2. Load the extension (`chrome://extensions` → Developer mode → Load unpacked → `extension/`).
3. Open chatgpt.com, logged in, in a new chat. Check the extension popup shows the server as
   running.
4. Have a backup: the demo GIF or a screen recording, in case the Wi-Fi fails.

During the talk:
1. Type: `My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a short refund request`.
2. Press Enter. Point at the **Check before sending** box: "this is all ChatGPT will see".
3. Click **Send redacted**. Point at your own message in the chat: it shows the tokens, because
   that is what the site received.
4. When the reply arrives, point at the real PAN and UPI in it: "restored on my laptop".
5. Optional: turn the extension off in the popup and show that the same text would go out in
   full. Turn it back on.

If the AI refuses, that is a good moment for story 5.

---

## Part 3: questions you may get

**Why not just use regex?**
Because the same digits can be a bank account, an order number or an OTP. Only the words
around them tell which. Regex finds candidates; context and NER decide.

**Why not use an AI model to find the personal data?**
Sending the text to an AI to find personal data would defeat the purpose. A local
model is possible, but the rule-based approach is fast (3 ms), explainable (every decision
traces to a rule) and needs no training data, which matters because real Indian PII cannot be
collected for training.

**Doesn't the AI company still learn something?**
Yes: that you have a PAN and a UPI ID, and what you want done with them. It never sees the
values. That is the trade-off that keeps the answer useful.

**How do you know it works on real messages and not only on your test data?**
The three tiers. The clean held-out sets were created after all rules were frozen. One is
written by hand, not from templates. We also report how uncertain the small set is.

**What happens if the AI changes the token, e.g. writes `PAN_1` without brackets?**
Restore accepts common variants (`[PAN_1]`, `PAN_1`, `[ PAN_1 ]`) and reports any token
that went missing or that it does not know.

**What if two different people's PANs are in one chat?**
Each distinct value gets its own token (`[PAN_1]`, `[PAN_2]`), and the same value always
gets the same token within one conversation.

**Is anything stored?**
Values live only in the server's memory and expire after an hour idle. The extension stores
only session ids, chat addresses and token numbers, never values or text.

**What happens if the local server is off?**
The extension blocks the send and shows a red notice. It never sends unprotected text silently.

**Why Presidio?**
It is open source, widely used and extensible: we could add Indian recognizers and compare
directly against it as a baseline.

**What was the hardest part?**
Names in Hinglish chat, and making the evaluation itself trustworthy (story 3).

---

## Where to look next

- [README.md](../README.md): setup, architecture diagram, full results and limitations.
- [docs/decisions.md](decisions.md): why each rule exists (D1–D10).
- [docs/evidence/](evidence/README.md): raw outputs behind every number.
- [docs/report_outline.md](report_outline.md): how the work maps to the NLP syllabus.
