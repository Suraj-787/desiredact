// Shows the real values in assistant replies: tokens like [PAN_1] in the rendered reply are
// replaced on screen. Display only: the site's copy button, its stored history and the text the
// LLM saw keep the tokens.
//
// A MutationObserver watches the page. When a reply's text changes (including while it streams
// in), its text nodes are checked for token-shaped text; each distinct candidate is looked up
// once through the background worker (POST /restore with this tab's session), and the text
// node's value is set to the restored text. Only nodeValue is changed, never the element
// structure, so the site's own renderer (React) can keep updating the same nodes.
//
// Known candidates are replaced at once; unknown ones are looked up and the node is redone when
// the answers arrive. Each node remembers the text the site put in it, and a redo always starts
// from that text, never from our own output: a restored value that itself looks like a token
// (a literal "[PAN_1]" the user typed, sent as [LITERAL_1]) is never restored a second time.
// Restoring keeps working when protection is switched off in the popup.
//
// Editors: text inside an editable element is never changed. Replies can be rendered by a
// read-only editor (ChatGPT's writing block is a ProseMirror view with contenteditable="false");
// ProseMirror ignores DOM changes while it is not editable, so restoring there stays display
// only. When such an element becomes editable, the tokens are put back first, so an edit can
// never pull a real value into the site's editor state; when it is read-only again, it is
// restored again.

(function () {
  "use strict";

  const P = globalThis.DesiRedactPage;
  const T = globalThis.DesiRedactTokens;
  if (!P || !P.site) return;
  const SEL = P.site.assistantMessage.join(",");
  const RETRY_MS = 5000;

  const values = new Map(); // candidate text -> restored text, or null if the server does not know it
  const pending = new Set(); // candidates being looked up
  const state = new WeakMap(); // text node -> {source: site's text, out: our text, complete}
  const changed = new Set(); // text nodes whose text we changed (to undo when they turn editable)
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
    return !parent || parent.isContentEditable || !!parent.closest("textarea, script, style, desiredact-ui");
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
    const out = T.replaceCandidates(source, (c) => values.get(c) ?? undefined);
    if (out !== text) {
      node.nodeValue = out;
      changed.add(node);
    }
    state.set(node, { source, out, complete });
  }

  function scan(root) {
    if (root.nodeType === Node.TEXT_NODE) return restoreNode(root);
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) restoreNode(n);
  }

  function scanAll() {
    for (const reply of document.querySelectorAll(SEL)) scan(reply);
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

  const observer = new MutationObserver((records) => {
    const roots = new Set();
    for (const r of records) {
      if (r.type === "attributes") {
        // contenteditable changed: undo before anyone can edit, redo once read-only again
        if (r.target.isContentEditable) undoIn(r.target);
        else if (P.closestAny(r.target, P.site.assistantMessage)) roots.add(r.target);
        continue;
      }
      if (r.type === "characterData") {
        if (P.closestAny(r.target, P.site.assistantMessage)) roots.add(r.target);
        continue;
      }
      const inReply = P.closestAny(r.target, P.site.assistantMessage);
      for (const n of r.addedNodes) {
        if (inReply) roots.add(n);
        else if (n.nodeType === Node.ELEMENT_NODE) {
          if (n.matches(SEL)) roots.add(n);
          else for (const reply of n.querySelectorAll(SEL)) roots.add(reply);
        }
      }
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
})();
