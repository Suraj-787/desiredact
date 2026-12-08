// Catches the send action (Enter, or a click on the send button), redacts the message through
// the local server, shows a preview of what will be sent, and on "Send" puts the redacted text
// into the chat input box and submits it.
//
// Fails closed: if the server is down, answers with an error, or the redacted text cannot be
// put into the box exactly, nothing is sent and a warning says why.
//
// Listeners are on `window` in the capture phase and this script runs at document_start, so
// they run before the site's own handlers (React's root listeners, ProseMirror's keymap).

(function () {
  "use strict";

  const P = globalThis.DesiRedactPage;
  const T = globalThis.DesiRedactTokens;
  if (!P || !P.site) return;
  const site = P.site;

  const START_SERVER = "uvicorn desiredact.server.app:app --port 8000";

  // Readable names for the preview; unknown types are shown as the server names them.
  const TYPE_NAMES = {
    IN_AADHAAR: "Aadhaar", IN_PAN: "PAN", UPI_ID: "UPI ID", IFSC: "IFSC", IN_PHONE: "phone",
    BANK_ACCOUNT: "bank account", IN_DL: "driving licence", PIN_CODE: "PIN code",
    IN_VEHICLE_REGISTRATION: "vehicle number", IN_VOTER: "voter ID", IN_PASSPORT: "passport",
    IN_GSTIN: "GSTIN", EMAIL_ADDRESS: "email", PERSON: "name", CREDIT_CARD: "card number",
    IP_ADDRESS: "IP address", LITERAL: "token-like text you typed",
  };

  let enabled = true; // until storage answers: fail closed
  chrome.storage.local.get({ enabled: true }).then(
    (v) => (enabled = v.enabled !== false),
    () => {}
  );
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area === "local" && changes.enabled) enabled = changes.enabled.newValue !== false;
  });

  let busy = false; // a message is being redacted, previewed or submitted
  let bypass = false; // our own submit is being dispatched
  let ownText = null; // normalized redacted text we last put in the box

  // ---------------------------------------------------------------- reading / writing the box

  const BLOCK = /^(P|DIV|PRE|H[1-6]|BLOCKQUOTE)$/;

  function isField(el) {
    return el instanceof HTMLTextAreaElement || el instanceof HTMLInputElement;
  }

  function blockText(node) {
    let out = "";
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) out += child.data;
      else if (child.nodeType === Node.ELEMENT_NODE) {
        if (child.tagName === "BR") {
          // ProseMirror ends every block with a placeholder <br>; it is not a line break
          if (child !== node.lastChild && !child.classList.contains("ProseMirror-trailingBreak")) out += "\n";
        } else out += blockText(child);
      }
    }
    return out;
  }

  /** Text in the message box, one line per paragraph. */
  function readComposer(el) {
    if (isField(el)) return el.value;
    const kids = [...el.childNodes].filter((n) => !(n.nodeType === Node.TEXT_NODE && !n.data.trim()));
    if (kids.length && kids.every((n) => n.nodeType === Node.ELEMENT_NODE && BLOCK.test(n.tagName))) {
      return kids.map(blockText).join("\n");
    }
    return el.innerText;
  }

  function selectAllIn(el) {
    const range = document.createRange();
    range.selectNodeContents(el);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
  }

  /** fn() true now and still true a moment later (editors may revert a change they reject). */
  async function settles(fn) {
    if (!(await P.waitFor(fn, 600))) return false;
    await new Promise((r) => setTimeout(r, 80));
    return !!fn();
  }

  /** Replace the box's content with `text` the way the site's editor accepts it. */
  async function putText(el, text) {
    const want = T.normalizeForCompare(text);
    const matches = () => T.normalizeForCompare(readComposer(el)) === want;
    el.focus();
    if (isField(el)) {
      const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, text); // React tracks the setter
      el.dispatchEvent(new Event("input", { bubbles: true }));
      return settles(matches);
    }
    // 1) insertText: fires beforeinput/input like typing; ProseMirror and Lexical pick it up.
    selectAllIn(el);
    document.execCommand("insertText", false, text);
    if (await settles(matches)) return true;
    // 2) A synthetic paste, which ProseMirror and Lexical handle themselves (no input rules).
    el.focus();
    selectAllIn(el);
    const data = new DataTransfer();
    data.setData("text/plain", text);
    el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
    return settles(matches);
  }

  function sendButtonReady() {
    const b = P.findSendButton();
    return b && !b.disabled && b.getAttribute("aria-disabled") !== "true" ? b : null;
  }

  /** Submit what is in the box; true once the box has emptied (the site took the message). */
  async function submit(composer) {
    const btn = await P.waitFor(sendButtonReady, 3000);
    bypass = true;
    try {
      if (btn) btn.click();
      else {
        composer.dispatchEvent(
          new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true })
        );
      }
    } finally {
      bypass = false;
    }
    const sent = await P.waitFor(() => {
      const c = P.findComposer();
      return !c || !T.normalizeForCompare(readComposer(c));
    }, 5000);
    return !!sent;
  }

  // ---------------------------------------------------------------- interception

  function block(e) {
    e.preventDefault();
    e.stopImmediatePropagation();
  }

  function maybeIntercept(e, composer) {
    if (bypass || !enabled) return;
    if (!composer) {
      block(e);
      ui.warn(
        "DesiRedact could not find the message box on this page, so nothing was sent. " +
          "The page layout may have changed (see extension/sites.js). " +
          "To send without protection, switch DesiRedact off in its popup."
      );
      return;
    }
    const text = readComposer(composer);
    const norm = T.normalizeForCompare(text);
    if (!norm) return; // empty box: nothing of ours to protect
    if (ownText !== null && norm === ownText) return; // already redacted by us; send as it is
    block(e);
    if (busy) return;
    run(composer, text);
  }

  window.addEventListener(
    "keydown",
    (e) => {
      if (e.key !== "Enter" || e.shiftKey || e.altKey || e.isComposing || e.keyCode === 229) return;
      const composer = P.closestAny(e.target, site.composer);
      if (composer) maybeIntercept(e, composer);
      // Composer selectors broken (none matches anywhere): Enter in a rich-text box is most likely
      // a send. Fail closed instead of letting raw text out.
      else if (e.target instanceof Element && e.target.isContentEditable && !P.findComposer()) {
        maybeIntercept(e, null);
      }
    },
    true
  );

  window.addEventListener(
    "click",
    (e) => {
      if (P.closestAny(e.target, site.sendButton)) maybeIntercept(e, P.findComposer());
    },
    true
  );

  // Backstop: a form submitted some other way while the box holds unredacted text.
  window.addEventListener(
    "submit",
    (e) => {
      const composer = P.findComposer();
      if (composer && e.target instanceof Element && e.target.contains(composer)) maybeIntercept(e, composer);
    },
    true
  );

  /** Highest token number per label shown in the open chat (numbers only, no text leaves). */
  function shownNumbers() {
    const chat = (P.site && P.site.conversation && P.queryFirstVisible(P.site.conversation)) || document.body;
    return T.highestNumbers(chat ? chat.textContent : "");
  }

  async function run(composer, original) {
    busy = true;
    try {
      const res = await P.ask({ type: "redact", text: original, seen: shownNumbers() });
      if (!res.ok) return ui.serverProblem(res);
      P.events.dispatchEvent(new CustomEvent("redacted", { detail: { tokens: res.tokens } }));
      if (!composer.isConnected || readComposer(composer) !== original) {
        return ui.warn("The message changed while DesiRedact was checking it. Nothing was sent; press Send again.");
      }
      const count = res.types.filter((t) => t !== "LITERAL").length;
      if (res.count === 0) {
        P.noteSending();
        if (await submit(composer)) ui.info("No personal data found, sent as typed.");
        else {
          P.noteNotSent();
          ui.warn("The site did not send the message. Press Send again.");
        }
        return;
      }
      if ((await ui.preview(res)) !== "send") {
        return ui.info("Not sent. Your message is still in the box.");
      }
      if (!composer.isConnected || readComposer(composer) !== original) {
        return ui.warn("The message changed while the preview was open. Nothing was sent; press Send again.");
      }
      if (!(await putText(composer, res.text))) {
        return ui.warn(
          "DesiRedact could not put the redacted text into the message box, so nothing was sent. " +
            "Check the box before sending: it may hold a mix of the original and redacted text."
        );
      }
      ownText = T.normalizeForCompare(res.text);
      P.noteSending();
      if (await submit(composer)) {
        ownText = null;
        if (count) P.ask({ type: "sent", count });
      } else {
        P.noteNotSent();
        ui.warn("The site did not send the message. The redacted text is in the box: press Send to send it as it is.");
      }
    } finally {
      busy = false;
    }
  }

  // ---------------------------------------------------------------- UI (preview + notices)

  const ui = (() => {
    let shadow = null;

    function mount() {
      if (shadow) return shadow;
      const host = document.createElement("desiredact-ui");
      host.style.all = "initial";
      shadow = host.attachShadow({ mode: "closed" });
      const style = document.createElement("style");
      style.textContent = CSS;
      shadow.append(style);
      document.documentElement.append(host);
      return shadow;
    }

    function el(tag, attrs, ...children) {
      const node = document.createElement(tag);
      for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
      node.append(...children.filter((c) => c !== null && c !== undefined));
      return node;
    }

    let noticeTimer = null;
    function notice(kind, ...content) {
      const root = mount();
      root.querySelector(".notice")?.remove();
      clearTimeout(noticeTimer);
      const close = el("button", { class: "close", "aria-label": "Dismiss" }, "×");
      const box = el(
        "div",
        { class: `notice ${kind}`, role: kind === "warn" ? "alert" : "status" },
        el("strong", {}, kind === "warn" ? "DesiRedact: not sent" : "DesiRedact"),
        el("div", {}, ...content),
        close
      );
      close.addEventListener("click", () => box.remove());
      root.append(box);
      if (kind === "info") noticeTimer = setTimeout(() => box.remove(), 3500);
    }

    function serverProblem(res) {
      if (res.error === "server_down") {
        notice(
          "warn",
          `${res.message} Nothing was sent. Start it with `,
          el("code", {}, START_SERVER),
          " , or switch DesiRedact off in its popup to send without protection."
        );
      } else notice("warn", `${res.message} Nothing was sent.`);
    }

    function preview(res) {
      const count = res.types.length;
      const root = mount();
      root.querySelector(".backdrop")?.remove();
      const byType = {};
      for (const t of res.types) {
        const name = TYPE_NAMES[t] || t;
        byType[name] = (byType[name] || 0) + 1;
      }
      const summary = Object.entries(byType)
        .map(([t, n]) => (n > 1 ? `${t} ×${n}` : t))
        .join(", ");
      const body = el("pre", { class: "text", tabindex: "0", "aria-label": "Text that will be sent" });
      for (const part of T.splitOnTokens(res.text)) {
        body.append(part.token ? el("mark", {}, part.text) : document.createTextNode(part.text));
      }
      const cancel = el("button", { class: "secondary" }, "Cancel");
      const send = el("button", { class: "primary" }, "Send redacted");
      const dialog = el(
        "div",
        { class: "dialog", role: "dialog", "aria-modal": "true", "aria-labelledby": "dr-title" },
        el("h2", { id: "dr-title" }, "Check before sending"),
        el(
          "p",
          { class: "summary" },
          count === 1 ? "1 value replaced" : `${count} values replaced`,
          summary ? `: ${summary}` : ""
        ),
        el("p", { class: "label" }, `${site.name} will receive:`),
        body,
        el("p", { class: "hint" }, "Real values stay on this computer and are shown again in the reply."),
        el("div", { class: "actions" }, cancel, send)
      );
      const backdrop = el("div", { class: "backdrop" }, dialog);
      root.append(backdrop);
      send.focus();

      return new Promise((resolve) => {
        function done(choice) {
          backdrop.remove();
          const c = P.findComposer();
          if (c) c.focus();
          resolve(choice);
        }
        cancel.addEventListener("click", () => done("cancel"));
        send.addEventListener("click", () => done("send"));
        backdrop.addEventListener("mousedown", (e) => {
          if (e.target === backdrop) done("cancel");
        });
        dialog.addEventListener("keydown", (e) => {
          e.stopPropagation(); // keep the site's shortcuts out of the dialog
          if (e.key === "Escape") done("cancel");
          else if (e.key === "Enter" && !e.shiftKey && e.target !== cancel) {
            e.preventDefault();
            done("send");
          } else if (e.key === "Tab") {
            // keep focus inside the dialog
            const stops = [body, cancel, send];
            const i = stops.indexOf(e.target);
            e.preventDefault();
            stops[(i + (e.shiftKey ? stops.length - 1 : 1)) % stops.length].focus();
          }
        });
      });
    }

    return {
      warn: (msg) => notice("warn", msg),
      info: (msg) => notice("info", msg),
      serverProblem,
      preview,
    };
  })();

  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
    .backdrop { position: fixed; inset: 0; z-index: 2147483646; background: rgba(15, 23, 20, .45);
      display: flex; align-items: center; justify-content: center; padding: 16px; }
    .dialog { width: min(560px, 100%); max-height: min(80vh, 640px); display: flex; flex-direction: column;
      background: #fff; color: #17211d; border-radius: 12px; padding: 20px;
      box-shadow: 0 12px 40px rgba(0,0,0,.25); }
    h2 { margin: 0 0 4px; font-size: 17px; font-weight: 650; }
    p { margin: 0; font-size: 13px; line-height: 1.45; }
    .summary { color: #1f6f50; font-weight: 600; margin-bottom: 12px; }
    .label { color: #4b5852; margin-bottom: 6px; }
    .hint { color: #4b5852; margin-top: 10px; }
    .text { margin: 0; padding: 12px; overflow: auto; flex: 1 1 auto; min-height: 60px;
      white-space: pre-wrap; word-break: break-word; font: 13px/1.5 ui-monospace, SFMono-Regular, Menlo, monospace;
      background: #f3f6f4; border: 1px solid #d5ddd8; border-radius: 8px; color: #17211d; }
    mark { background: #d7efe3; color: #0f4a33; border-radius: 4px; padding: 0 2px; font-weight: 600; }
    .actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
    button { font-size: 14px; border-radius: 8px; padding: 8px 14px; cursor: pointer; border: 1px solid transparent; }
    .primary { background: #1f6f50; color: #fff; }
    .primary:hover { background: #185a41; }
    .secondary { background: #fff; color: #17211d; border-color: #c2ccc6; }
    .secondary:hover { background: #f3f6f4; }
    button:focus-visible, .text:focus-visible { outline: 3px solid #5aa883; outline-offset: 2px; }
    .notice { position: fixed; top: 16px; left: 50%; transform: translateX(-50%); z-index: 2147483647;
      width: min(560px, calc(100% - 32px)); padding: 12px 40px 12px 14px; border-radius: 10px;
      font-size: 13px; line-height: 1.45; box-shadow: 0 8px 28px rgba(0,0,0,.2); }
    .notice strong { display: block; margin-bottom: 2px; font-size: 14px; }
    .notice.warn { background: #fff4f2; color: #6b1d12; border: 1px solid #e9a99c; }
    .notice.info { background: #f0f8f4; color: #17402f; border: 1px solid #a9d3bd; }
    .notice code { font: 12px ui-monospace, Menlo, monospace; background: rgba(0,0,0,.06); padding: 1px 4px; border-radius: 4px; user-select: all; }
    .close { position: absolute; top: 6px; right: 6px; padding: 2px 8px; background: transparent; color: inherit; font-size: 18px; line-height: 1; }
    @media (prefers-color-scheme: dark) {
      .dialog { background: #1c2321; color: #e7eeea; }
      .label, .hint { color: #a9b6b0; }
      .summary { color: #7fd1a8; }
      .text { background: #141a18; border-color: #34403b; color: #e7eeea; }
      mark { background: #24513d; color: #d7f5e6; }
      .secondary { background: #1c2321; color: #e7eeea; border-color: #46534d; }
      .secondary:hover { background: #26302c; }
      .notice.warn { background: #3a1d18; color: #ffd9d0; border-color: #7a3a2e; }
      .notice.info { background: #17302a; color: #d1f0e0; border-color: #2f6a52; }
    }
  `;
})();
