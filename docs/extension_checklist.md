# Extension: manual test checklist

Chat sites change their markup often, and the extension finds the message box, the send button
and the replies with CSS selectors (`extension/sites.js`). Automated tests cannot log in to
ChatGPT or Claude, so run this checklist by hand:

- after loading the extension for the first time,
- after any change to `extension/`,
- whenever ChatGPT or Claude changes its look, and before a demo.

Run every section on **chatgpt.com** and then on **claude.ai**. Takes about 15 minutes per site.

## Use only these fake values

Never type real personal data while testing. All of these values are synthetic. The Aadhaar
numbers were built for this test: one passes the Verhoeff check, the other fails it on purpose.

| What | Fake value |
|---|---|
| PAN | `ABCPK1234F` |
| UPI ID | `ritvik@okhdfcbank` |
| Phone | `9876543210` |
| IFSC | `HDFC0001234` |
| Bank account | `50100234567890` |
| Name | `Ritvik Sharma` |
| Aadhaar (valid check digit) | `2345 6789 0124` |
| 12 digits, **invalid** check digit | `2345 6789 0123` |
| PIN code | `560001` |

Each message below is in a code block. Copy it exactly. The expected text is what
`/redact` returns for it (checked against the server).

## 0. Setup

- [ ] Server running: `uvicorn desiredact.server.app:app --port 8000`.
- [ ] Extension loaded (README → *Browser extension*). In `chrome://extensions` DesiRedact
      shows no red **Errors** button.
- [ ] Pin the extension (puzzle icon → pin) so its badge is visible.
- [ ] Log in to the site and open a **new chat**. ChatGPT's *Temporary chat* keeps the
      test out of your history.
- [ ] If the tab was already open before you loaded the extension, **reload it**.

## A. Selectors (popup → "This tab")

- [ ] Popup says **ChatGPT page** / **Claude page**.
- [ ] ✓ **Message box found**.
- [ ] Type one letter in the box, open the popup again: ✓ **Send button found**. Delete the letter.
- [ ] Server line: green, **Running · \<model\>**.
- [ ] After the first exchange (section B): ✓ **N of your messages found** and
      ✓ **N values shown in replies**.

If any of these fail, see *When something breaks* at the end before going on.

## B. Send with Enter

Type, then press **Enter**:

```
My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request
```

- [ ] A **Check before sending** dialog opens. The page sends nothing yet: no new message
      appears in the chat.
- [ ] It says **2 values replaced: PAN, UPI ID** and shows exactly:
      `My PAN is [PAN_1] and UPI is [UPI_1], draft a refund request`
- [ ] Click **Send redacted**. Your message in the chat reads
      `My PAN is [PAN_1] and UPI is [UPI_1], ...`. This is what the site and the LLM received.
- [ ] The message box is empty afterwards.
- [ ] In the reply, `ABCPK1234F` and `ritvik@okhdfcbank` appear wherever the model wrote the
      tokens. No `[PAN_1]` / `[UPI_1]` is left on screen.
- [ ] Badge on the extension icon: **2**. Popup: **2 values redacted**.

## C. Send with the send button

Type, then **click the site's send button** (not Enter):

```
Call me on 9876543210. IFSC HDFC0001234, a/c no 50100234567890.
```

- [ ] The dialog opens and shows
      `Call me on [PHONE_1]. IFSC [IFSC_1], a/c no [BANK_ACCOUNT_1].`
- [ ] **Send redacted** → your chat message shows the three tokens. The badge is now **5**.

If the message goes out *without* a dialog, the `sendButton` selector is broken and **raw text
was sent**. Stop and fix `sites.js` (see the end of this file).

## D. Cancel

Type, press Enter:

```
My name is Ritvik Sharma and my Aadhaar is 2345 6789 0124
```

- [ ] Dialog shows `My name is [PERSON_1] and my Aadhaar is [AADHAAR_1]`.
- [ ] Press **Escape**. The dialog closes and a green note says *Not sent*.
- [ ] Nothing new appears in the chat. The box still holds your original text, unchanged.
- [ ] Press Enter again, click **Cancel**: same result. Click outside the dialog: same result.
- [ ] Press Enter again and click **Send redacted** → sent with the two tokens.

## E. Restoring a streamed reply

Send (and confirm in the dialog):

```
Repeat my PAN ABCPK1234F and UPI ritvik@okhdfcbank back to me as a bulleted list, then write a three-paragraph refund request that uses both of them several times.
```

- [ ] **While the reply is still streaming**, the values appear in place of the tokens as each
      line arrives. A token may show for a split second the first time the model writes it in an
      unusual form (`PAN_1`, `[ PAN 1 ]`). It should not stay.
- [ ] When streaming has finished, no `[PAN_1]` / `[UPI_1]` / `PAN_1` is left anywhere in the
      reply, including bold text, list items and code blocks.
- [ ] Click the site's **copy** button on the reply and paste it into a text editor: it contains
      the **tokens**, not the values. This is expected: restoring is display-only.
- [ ] Your own message bubble still shows the tokens. This is also expected.
- [ ] **ChatGPT email/letter card** ("Request for Refund" with *Recipients* and
      *Connect email*): values are shown in it while it streams. Its copy button and
      *Connect email* use the tokens.
- [ ] The **newest** card becomes editable when streaming ends, and ChatGPT redraws parts of
      it. The redrawn parts show tokens (expected: the extension never writes into editable
      text, or the value would enter ChatGPT's draft). Parts that were not redrawn keep the
      values.
- [ ] Click into that card. Any values still shown turn back into **tokens at once**, before
      you can type. If you ever see a real value **while typing in the card**, stop and report it.
- [ ] Send another message. The previous card is now read-only and shows the values everywhere.
- [ ] Popup → *This tab*: **N values shown in replies** is more than 0, and there is no red
      *split across page elements* line.

## F. Nothing to redact (hard negatives)

Send:

```
Order 4471 cost Rs 1,299 on 12/03/2024. OTP 482913. Invoice 2345 6789 0123.
```

- [ ] **No dialog.** A green note says *No personal data found, sent as typed*, and the message
      goes out unchanged. The invalid-checksum 12-digit number is **not** treated as an Aadhaar.
- [ ] The badge count does not change.

## G. Multi-line message

Type `Line one: PAN ABCPK1234F`, press **Shift+Enter**, type `Line two: nothing here`, then
press Enter.

- [ ] Shift+Enter only made a new line. Nothing was sent at that point.
- [ ] The dialog shows two lines: `Line one: PAN [PAN_1]` / `Line two: nothing here`. The PAN
      gets **the same token as in B** (`[PAN_1]`, not `[PAN_2]`).
- [ ] **Send redacted** → your chat message keeps the two lines.

## H. Token-like text you type yourself

Send:

```
What does [PAN_1] mean?
```

- [ ] The dialog shows `What does [LITERAL_1] mean?` (*1 value replaced: token-like text you typed*).
- [ ] In the reply, `[LITERAL_1]` is shown as `[PAN_1]`. The real PAN `ABCPK1234F` is **not**
      shown in that place.

## I. E-mail is not a UPI ID; address PIN code

Send:

```
Pay ritvik@gmail.com or ritvik@okhdfcbank. Ship to Flat 4B, MG Road, Bengaluru 560001
```

- [ ] Dialog: `Pay [EMAIL_1] or [UPI_1]. Ship to Flat 4B, MG Road, Bengaluru [PINCODE_1]`.
      The Gmail address is an `EMAIL`, not a `UPI`. The UPI ID gets `[UPI_1]` again.

## J. Server not running

- [ ] Stop the server (Ctrl+C in its terminal).
- [ ] Popup: red **Not running at localhost:8000** plus the start command.
- [ ] Type the message from B and press Enter. A red **DesiRedact: not sent** notice says the
      server is not running. **Nothing is sent** and your text stays in the box.
- [ ] Click the send button instead: same result.
- [ ] Start the server again. Enter now opens the dialog as usual.

Note: the server keeps the token ↔ value table in memory only. After a restart it cannot restore
replies from before the restart; they keep showing tokens. New values in the same chat get new
numbers (section L checks this), so an old token never shows a different value.

## K. Switched off

- [ ] Popup → switch **Protect messages** off. The text under it says messages are sent as typed.
- [ ] Send `Off test: PAN ABCPK1234F`: no dialog, and the site receives the raw fake PAN. This
      is the expected behaviour when switched off.
- [ ] Earlier replies still show restored values.
- [ ] Switch it back **on** and check that the next message opens the dialog again.

## L. Reload and sessions

Each conversation has its own session, keyed by its address (`/c/…` on ChatGPT, `/chat/…` on
Claude). Start a **new chat** for this section and send the message from B in it first. A chat
used before the server was restarted (for example the chat from J) cannot show its old values
any more; the last check below uses one.

- [ ] Reload the chat tab. Earlier replies show the real values again (server not restarted,
      less than an hour idle).
- [ ] The badge count is kept after the reload.
- [ ] **Same chat, second tab:** copy the chat's address into a new tab and send
      `Again: PAN ABCPK1234F`. The dialog shows `[PAN_1]` (the same token as in the first tab)
      and the reply shows the real PAN.
- [ ] **New chat:** open a new chat (no address yet) and send `My PAN is XYZPK9876Q, check it`.
      It becomes `[PAN_1]`: each chat numbers on its own. After the reply, the address changes
      to the new chat's address; send `And XYZPK9876Q again`: still `[PAN_1]`.
- [ ] Go back to the first chat: its replies still show `ABCPK1234F`, never `XYZPK9876Q`.
- [ ] **Server restart:** stop and start the server, then in the first chat send
      `Use PAN LMNPK5555Z instead`. The dialog shows `[PAN_2]`, not `[PAN_1]`, and the reply
      shows `LMNPK5555Z`.
- [ ] Reload that tab. Replies from before the restart show `[PAN_1]` as a token (the server no
      longer has its value); they never show `LMNPK5555Z`.
- [ ] **A chat with old tokens:** open an older chat whose replies show `[PAN_1]` as a token
      (for example the chat used for A–K). Send `My PAN is QRSPK2468T`. The dialog shows
      `[PAN_2]` (or higher), never `[PAN_1]`: numbers shown in the chat are never reused, even
      for a chat the extension has no record of.

## M. Extension reloaded under an open tab

- [ ] In `chrome://extensions`, click DesiRedact's reload icon. **Do not** reload the chat tab.
- [ ] Type the message from B and press Enter. A red notice says DesiRedact was reloaded and
      the page needs a reload. **Nothing is sent.**
- [ ] Reload the tab and everything works again.
- [ ] After that reload, earlier replies are still restored and the badge count is unchanged:
      the chat keeps its session across an extension reload.

## Known gaps (not covered; do not rely on them)

- **Editing an earlier message** (pencil icon) and saving it is not intercepted. The edited
  text goes out raw.
- Files, images, voice input and text inside attachments are not checked.
- The site's copy button, shared links and exported chats contain tokens, not values.
- If a token is split across two differently formatted pieces of text in the reply (half of it
  in bold), it stays a token.
- Enter is treated as "send". With a site setting where Enter adds a new line, the extension
  still treats Enter as send.

## When something breaks

All selectors are in `extension/sites.js`. To fix one:

1. Right-click the element on the page and choose **Inspect**.
2. Pick a stable attribute (`data-testid`, `aria-label`, `id`, `data-message-author-role`).
3. Add a new selector at the **front** of the right list.
4. Reload the extension in `chrome://extensions`, then reload the chat tab.
5. Re-run sections A–E.

| Symptom | Key in `sites.js` | Safe or unsafe? |
|---|---|---|
| Popup: ✗ *Message box not found*; Enter shows *could not find the message box* | `composer` | safe: nothing is sent |
| Message sent **without a dialog** when clicking the send button | `sendButton` | **unsafe: raw text sent** |
| After *Send redacted* a notice says *the site did not send the message* | `sendButton` (the extension cannot click it) | safe: redacted text is left in the box. Press Send yourself: it is not redacted twice. |
| *Could not put the redacted text into the message box* | `composer` matches the wrong element, or the editor rejected the input | safe: nothing sent. Check the box before sending by hand. |
| Replies keep showing `[PAN_1]` and the popup shows ✗ *tokens are split across page elements* | none: the site splits tokens over several elements; `restore.js` must match across them | safe: display only |
| Replies keep showing `[PAN_1]`, popup says *No values shown in replies yet*, no split line | not a selector: check the service worker's Network tab for failing `/restore` calls | safe: display only |
| **Your own** messages show real values instead of tokens | `userMessage` | safe: display only, but it hides what was sent |

To see what the background worker is doing, go to `chrome://extensions` → DesiRedact →
**service worker** (opens DevTools). The **Network** tab lists the `/redact` and `/restore`
calls. Message text is never logged.
