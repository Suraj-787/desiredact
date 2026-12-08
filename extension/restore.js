// Shows the real values in the chat: tokens like [PAN_1] are replaced on screen. Display only:
// the site's copy button, its stored history and the text the LLM saw keep the tokens.
//
// Where: everywhere on the page except your own messages (sites.js `userMessage`: they show
// what the site received), anything editable, and form fields. Replies are deliberately not
// located by selector; their markup changes too often. Only tokens this tab's session issued
// are replaced (the server decides), so text elsewhere on the page cannot pick up a value.
//
// How: a MutationObserver sees every text change, also while a reply streams in. Each distinct
// candidate is looked up once through the background worker (POST /restore with this tab's
// session) and the text node's value is set to the restored text. Only nodeValue is changed,
// never the element structure, so the site's renderer (React) keeps updating the same nodes.
// Known candidates are replaced at once; unknown ones are looked up and the node is redone when
// the answers arrive. Each node remembers the text the site put in it, and a redo always starts
// from that text, never from our own output, so a restored value that looks like a token (a
// literal "[PAN_1]" the user typed, sent as [LITERAL_1]) is never restored a second time.
//
// Editors. Some replies are rendered by an editor (ChatGPT's email/letter "writing block" is a
// ProseMirror view). While it is read-only, ProseMirror ignores DOM changes, so restoring is
// display-only. Text is never written while an element is editable: ProseMirror would read the
// change into its state, and the real value could reach the site (its draft, "Connect email").
// When a restored block becomes editable the values stay on screen, but the tokens are put back
// the moment you click, focus, or type into it, before any edit can happen. When it is
// read-only again, it is restored again.
//
// Restoring keeps working when protection is switched off in the popup.

(function () {
  "use strict";

  const P = globalThis.DesiRedactPage;
  const T = globalThis.DesiRedactTokens;
  if (!P || !P.site) return;
  const USER = P.site.userMessage.join(",");
  const RETRY_MS = 5000;
  const BLOCKS = "p, li, td, th, h1, h2, h3, h4, h5, h6, pre, blockquote";

  const values = new Map(); // candidate text -> restored text, or null if the server does not know it
  const pending = new Set(); // candidates being looked up
  const state = new WeakMap(); // text node -> {source: site's text, out: our text, complete, replaced}
  const changed = new Set(); // text nodes whose text we changed
  let retryAt = 0; // after a failed lookup, do not ask again before this time
  let rescanTimer = null;

  // New tokens were issued: forget what candidates meant (the server may have restarted and
  // reissued [PAN_1] for another value), and look up the new tokens now, so they are known
  // before the reply starts streaming in.
  P.events.addEventListener("redacted", (e) => {
    values.clear();
    for (const token of (e.detail && e.detail.tokens) || []) lookUp(token);
  });

  function scheduleRescan(delay) {
    if (rescanTimer !== null) return;
    rescanTimer = setTimeout(() => {
      rescanTimer = null;
      scanAll();
    }, delay);
  }

  async function lookUp(cand) {
    if (pending.has(cand) || Date.now() < retryAt) return;
    pending.add(cand);
    try {
      const res = await P.ask({ type: "restore", text: cand });
      if (res.ok) values.set(cand, res.changed ? res.text : null);
      else {
        retryAt = Date.now() + RETRY_MS;
        scheduleRescan(RETRY_MS);
        return;
      }
    } finally {
      pending.delete(cand);
    }
    scheduleRescan(0);
  }

  function skip(node) {
    const parent = node.parentElement;
    return (
      !parent ||
      parent.isContentEditable ||
      !!parent.closest("textarea, input, script, style, noscript, title, desiredact-ui") ||
      (USER !== "" && !!parent.closest(USER))
    );
  }

  function restoreNode(node) {
    const text = node.nodeValue;
    if (!text || skip(node)) return;
    const prev = state.get(node);
    const ours = prev !== undefined && prev.out === text; // unchanged since we last wrote it
    if (ours && prev.complete) return;
    const source = ours ? prev.source : text;
    const cands = T.findCandidates(source);
    if (!cands.length) return;
    let complete = true;
    for (const c of cands) {
      if (!values.has(c.text)) {
        complete = false;
        lookUp(c.text); // the node is redone when the answer arrives
      }
    }
    let replaced = 0;
    const out = T.replaceCandidates(source, (c) => {
      const v = values.get(c);
      if (typeof v === "string") replaced++;
      return v ?? undefined;
    });
    if (out !== text) {
      node.nodeValue = out;
      changed.add(node);
    }
    state.set(node, { source, out, complete, replaced });
  }

  function scan(root) {
    if (root.nodeType === Node.TEXT_NODE) return restoreNode(root);
    if (root.nodeType !== Node.ELEMENT_NODE) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) restoreNode(n);
  }

  function scanAll() {
    if (document.body) scan(document.body);
  }

  /** Put the site's own text back in every node we changed inside `el`. */
  function undoIn(el) {
    for (const node of changed) {
      if (!node.isConnected) {
        changed.delete(node);
        continue;
      }
      if (!el.contains(node)) continue;
      const st = state.get(node);
      if (st && node.nodeValue === st.out) node.nodeValue = st.source;
      state.delete(node);
      changed.delete(node);
    }
  }

  /** Outermost editable ancestor-or-self of `el` (the editor's root), or null. */
  function editableRoot(el) {
    if (!(el instanceof Element) || !el.isContentEditable) return null;
    let root = el;
    while (root.parentElement && root.parentElement.isContentEditable) root = root.parentElement;
    return root;
  }

  // Before anything can be edited in a block we restored: put the tokens back. Capture phase on
  // window runs before the editor's own handlers and before focus/selection move.
  for (const type of ["pointerdown", "mousedown", "focusin", "keydown", "beforeinput", "paste", "drop", "compositionstart"]) {
    window.addEventListener(
      type,
      (e) => {
        const root = editableRoot(e.target);
        if (root && changed.size) undoIn(root);
      },
      true
    );
  }

  const observer = new MutationObserver((records) => {
    const roots = new Set();
    for (const r of records) {
      if (r.type === "attributes") {
        // Became read-only: restore it (again). Became editable while focused: undo now.
        // Became editable otherwise: leave the values on screen (see the editor notes above).
        if (!r.target.isContentEditable) roots.add(r.target);
        else if (r.target.contains(document.activeElement)) undoIn(r.target);
        continue;
      }
      if (r.type === "characterData") {
        roots.add(r.target);
        continue;
      }
      for (const n of r.addedNodes) roots.add(n);
    }
    for (const root of roots) if (root.isConnected) scan(root);
  });

  observer.observe(document.documentElement, {
    childList: true,
    subtree: true,
    characterData: true,
    attributes: true,
    attributeFilter: ["contenteditable"],
  });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", scanAll, { once: true });
  else scanAll();

  // ---------------------------------------------------------------- popup diagnostics

  /** Tokens that only exist across several text nodes of one block (never restored). */
  function splitTokens() {
    const split = [];
    for (const block of document.body.querySelectorAll(BLOCKS)) {
      if ((USER && block.closest(USER)) || block.isContentEditable) continue;
      if (block.querySelector(BLOCKS)) continue; // innermost blocks only
      if (!/\d/.test(block.textContent)) continue; // cheap pre-check: every token has a digit
      // Compare the site's own text (before restoring), joined across nodes vs node by node.
      let joined = "";
      const inNodes = new Set();
      const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        const st = state.get(n);
        const src = st && st.out === n.nodeValue ? st.source : n.nodeValue;
        joined += src;
        for (const c of T.findCandidates(src)) inNodes.add(c.text);
      }
      for (const c of T.findCandidates(joined)) if (!inNodes.has(c.text)) split.push(c.text);
    }
    return split;
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (!msg || msg.type !== "probe") return;
    let shown = 0;
    for (const node of changed) {
      const st = state.get(node);
      if (node.isConnected && st && node.nodeValue === st.out) shown += st.replaced;
    }
    sendResponse({
      site: P.site.name,
      composer: !!P.findComposer(),
      sendButton: !!P.findSendButton(),
      userMessages: USER ? document.querySelectorAll(USER).length : 0,
      shown,
      split: splitTokens(), // token names only, never values
    });
  });
})();
