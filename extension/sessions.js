// Which server session a message belongs to, and which token numbers it has already used.
// Pure functions over a plain state object; background.js loads and saves the state
// (chrome.storage.local) and tests/js/sessions.test.js tests these directly.
//
// One session per conversation, keyed by the chat's address ("chatgpt:<id>", "claude:<uuid>",
// see sites.js conversationKey). A new chat has no address until its first message is sent, so
// a tab without an address uses the tab's own session; when the chat's address appears, the
// conversation adopts that session (and the tab gets a fresh one for its next new chat).
//
// Each entry also keeps the highest token number used per label ({PAN: 2, UPI: 1}). It is sent
// with every /redact as `taken`, so after the server forgets a session (restart, idle expiry)
// new values get new numbers and old replies never show a wrong value.
//
// Stored: session ids, conversation keys, highest numbers per label, last-used time. Never
// values or message text.
//
// state = {
//   conversations: { [key]: { sid, taken: {LABEL: n}, used: ms } },  // at most MAX_CONVERSATIONS
//   tabs:          { [tabId]: { sid, taken: {LABEL: n} } },          // pages without an address
// }

(function (root) {
  "use strict";

  const MAX_CONVERSATIONS = 200;
  const TOKEN = /^\[([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*)_(\d{1,6})\]$/;

  function emptyState() {
    return { conversations: {}, tabs: {} };
  }

  /** Normalise whatever storage held into a valid state object. */
  function load(raw) {
    const s = emptyState();
    if (raw && typeof raw === "object") {
      if (raw.conversations && typeof raw.conversations === "object") s.conversations = raw.conversations;
      if (raw.tabs && typeof raw.tabs === "object") s.tabs = raw.tabs;
    }
    return s;
  }

  /** Drop the least recently used conversations beyond `cap`. Returns the dropped keys. */
  function prune(state, cap = MAX_CONVERSATIONS) {
    const keys = Object.keys(state.conversations);
    if (keys.length <= cap) return [];
    keys.sort((a, b) => (state.conversations[a].used || 0) - (state.conversations[b].used || 0));
    const drop = keys.slice(0, keys.length - cap);
    for (const k of drop) delete state.conversations[k];
    return drop;
  }

  /**
   * The session entry for a message, created if needed (mutates state).
   * opts: {tabId, conversation: key or null, adopt: bool, now: ms, newId: () => string}
   * `adopt` = the tab sent a message from a new chat (no address) and the address has now
   * appeared: an unknown conversation takes over the tab's session instead of a new one.
   * Returns the entry object ({sid, taken, ...}); later record() calls update it in place.
   */
  function resolve(state, { tabId, conversation, adopt, now, newId }) {
    if (conversation) {
      let entry = state.conversations[conversation];
      if (!entry) {
        const tab = state.tabs[tabId];
        if (adopt && tab) {
          entry = { sid: tab.sid, taken: { ...tab.taken } };
          delete state.tabs[tabId]; // its next new chat starts a fresh session
        } else {
          entry = { sid: newId(), taken: {} };
        }
        state.conversations[conversation] = entry;
      }
      entry.used = now;
      prune(state);
      return entry;
    }
    if (!state.tabs[tabId]) state.tabs[tabId] = { sid: newId(), taken: {} };
    return state.tabs[tabId];
  }

  /** Raise entry.taken to cover the given tokens ("[PAN_2]" -> PAN >= 2). Returns entry. */
  function record(entry, tokens) {
    for (const token of tokens || []) {
      const m = TOKEN.exec(token);
      if (!m) continue;
      const n = Number(m[2]);
      if (n > (entry.taken[m[1]] || 0)) entry.taken[m[1]] = n;
    }
    return entry;
  }

  /**
   * Raise entry.taken to at least `numbers` ({LABEL: n}, from the tokens shown on the page),
   * keeping only labels in `known` (the server's token labels) and numbers 1..maxNumber.
   * Returns entry.
   */
  function raise(entry, numbers, known, maxNumber = 99999) {
    if (!numbers || typeof numbers !== "object" || !known) return entry;
    for (const [label, n] of Object.entries(numbers)) {
      if (!known.has(label) || !Number.isInteger(n) || n < 1 || n > maxNumber) continue;
      if (n > (entry.taken[label] || 0)) entry.taken[label] = n;
    }
    return entry;
  }

  /** record() on whichever entry holds session `sid` (it may have been adopted meanwhile). */
  function recordFor(state, sid, tokens) {
    for (const entry of [...Object.values(state.conversations), ...Object.values(state.tabs)]) {
      if (entry.sid === sid) return record(entry, tokens);
    }
    return null; // dropped by the LRU cap in the meantime
  }

  /** Forget tab sessions of tabs that no longer exist. Returns the dropped tab ids. */
  function pruneTabs(state, liveTabIds) {
    const live = new Set([...liveTabIds].map(String));
    const drop = Object.keys(state.tabs).filter((id) => !live.has(String(id)));
    for (const id of drop) delete state.tabs[id];
    return drop;
  }

  const api = { MAX_CONVERSATIONS, emptyState, load, prune, resolve, record, raise, recordFor, pruneTabs };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.DesiRedactSessions = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
