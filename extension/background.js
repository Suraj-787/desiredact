// DesiRedact background service worker.
//
// The content script runs in the chat page's origin, where CORS blocks calls to localhost, so
// every server call goes through here. Messages (chrome.runtime.sendMessage):
//
//   {type: "redact",  text, conversation, adopt, seen} -> {ok, text, tokens, types, count}
//   {type: "restore", text, conversation, adopt} -> {ok, text, changed}
//   {type: "sent",    count}  -> {ok}          adds to the tab's "values redacted" count
//   {type: "health"}          -> {ok, model, apiKey} or {ok: false, ...}
//   {type: "tabStatus", tabId}-> {ok, count}                          (popup)
//
// `conversation` is the chat's key from its address (sites.js conversationKey), or null for a
// new chat that has no address yet; `adopt` asks an unknown conversation to take over the tab's
// session (sessions.js explains the rules). Every /redact carries `taken`, the highest token
// numbers this conversation has used, so numbers are never reused after the server forgets a
// session. `seen` ({LABEL: n}) is the highest token number per label shown in the open chat; it
// raises `taken` too, so a chat with no stored numbers (opened before an update, or dropped by
// the 200-chat cap) still never reuses one. Only labels the server lists in /health are kept,
// because the server rejects unknown labels.
//
// Failures come back as {ok: false, error, message}: error is "server_down" (nothing listening,
// or timeout) or "server_error" (the server answered with an error).
//
// Privacy: message text is never logged or stored. chrome.storage.local holds the session state
// (session ids, conversation keys, highest token number per label; see sessions.js), the on/off
// switch and per-tab counts. It is storage.local, not storage.session, because Chrome clears
// storage.session whenever the extension is reloaded.

importScripts("sites.js", "sessions.js");
const S = globalThis.DesiRedactSessions;

const SERVER = "http://localhost:8000";
const REDACT_TIMEOUT_MS = 15000; // the first call after server start loads spaCy
const RESTORE_TIMEOUT_MS = 8000;
const HEALTH_TIMEOUT_MS = 2000;
const STATE_KEY = "sessions";

const countKey = (tabId) => `count:${tabId}`;
const store = chrome.storage.local;

// All reads and writes of the session state go through this queue, so concurrent messages (a
// page with many old replies sends many lookups at once) never create two sessions for one
// conversation or lose an update.
let queue = Promise.resolve();
let cached = null; // the state, once loaded; dropped with the worker

function withSessions(fn) {
  const run = queue.then(async () => {
    if (!cached) cached = S.load((await store.get(STATE_KEY))[STATE_KEY]);
    const result = fn(cached);
    await store.set({ [STATE_KEY]: cached });
    return result;
  });
  queue = run.catch(() => {});
  return run;
}

/** {sid, taken} for a message from a tab (copies, safe to use outside the queue). `known`: the
 * server's token labels, to raise taken by msg.seen (redact only). */
function sessionFor(tabId, msg, known) {
  return withSessions((state) => {
    const entry = S.resolve(state, {
      tabId,
      conversation: typeof msg.conversation === "string" ? msg.conversation : null,
      adopt: msg.adopt === true,
      now: Date.now(),
      newId: () => `s-${crypto.randomUUID()}`,
    });
    if (known) S.raise(entry, msg.seen, known);
    return { sid: entry.sid, taken: { ...entry.taken } };
  });
}

/** Drop state of tabs that no longer exist (tab ids restart with the browser). */
async function pruneTabs() {
  const live = new Set((await chrome.tabs.query({})).map((t) => t.id));
  await withSessions((state) => S.pruneTabs(state, live));
  const stale = Object.keys(await store.get(null)).filter((k) => {
    if (/^sid:\d+$/.test(k)) return true; // per-tab session ids of older versions
    const m = /^count:(\d+)$/.exec(k);
    return m && !live.has(Number(m[1]));
  });
  if (stale.length) await store.remove(stale);
}

async function call(method, path, body, timeoutMs) {
  let resp;
  try {
    resp = await fetch(SERVER + path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch (err) {
    const timedOut = err && (err.name === "TimeoutError" || err.name === "AbortError");
    return {
      ok: false,
      error: "server_down",
      message: timedOut
        ? `The DesiRedact server at ${SERVER} did not answer in time.`
        : `The DesiRedact server is not running at ${SERVER}.`,
    };
  }
  let data = null;
  try {
    data = await resp.json();
  } catch (_) {
    /* non-JSON body */
  }
  if (!resp.ok) {
    const detail = data && data.error && data.error.message ? data.error.message : `HTTP ${resp.status}`;
    return { ok: false, error: "server_error", message: `The DesiRedact server returned an error: ${detail}` };
  }
  return { ok: true, data };
}

// The server's token labels (from /health), kept while the worker lives.
let labels = null;
async function knownLabels() {
  if (labels) return labels;
  const res = await call("GET", "/health", null, HEALTH_TIMEOUT_MS);
  if (res.ok && Array.isArray(res.data.token_labels)) labels = new Set(res.data.token_labels);
  return labels; // null if unavailable: then only stored numbers are sent
}

async function updateBadge(tabId) {
  const key = countKey(tabId);
  const count = (await store.get(key))[key] || 0;
  try {
    await chrome.action.setBadgeBackgroundColor({ tabId, color: "#1f6f50" });
    await chrome.action.setBadgeText({ tabId, text: count ? String(count) : "" });
  } catch (_) {
    /* tab already closed */
  }
}

async function handle(msg, sender) {
  const tabId = sender.tab ? sender.tab.id : msg.tabId;
  switch (msg && msg.type) {
    case "redact": {
      if (tabId === undefined) return { ok: false, error: "bad_request", message: "redact needs a tab" };
      const known = msg.seen ? await knownLabels() : null;
      const { sid, taken } = await sessionFor(tabId, msg, known);
      const body = { session_id: sid, text: String(msg.text) };
      if (Object.keys(taken).length) body.taken = taken;
      const res = await call("POST", "/redact", body, REDACT_TIMEOUT_MS);
      if (!res.ok) return res;
      const tokens = res.data.tokens || [];
      await withSessions((state) => S.recordFor(state, sid, tokens));
      const entities = res.data.entities || [];
      return {
        ok: true,
        text: res.data.text,
        tokens,
        types: entities.map((e) => e.entity_type),
        count: entities.length,
      };
    }
    case "restore": {
      if (tabId === undefined) return { ok: false, error: "bad_request", message: "restore needs a tab" };
      const { sid } = await sessionFor(tabId, msg);
      const text = String(msg.text);
      const res = await call("POST", "/restore", { session_id: sid, text }, RESTORE_TIMEOUT_MS);
      if (!res.ok) return res;
      return { ok: true, text: res.data.text, changed: res.data.text !== text };
    }
    case "sent": {
      if (tabId === undefined) return { ok: false, error: "bad_request", message: "sent needs a tab" };
      const key = countKey(tabId);
      const current = (await store.get(key))[key] || 0;
      await store.set({ [key]: current + (Number(msg.count) || 0) });
      await updateBadge(tabId);
      return { ok: true };
    }
    case "health": {
      const res = await call("GET", "/health", null, HEALTH_TIMEOUT_MS);
      if (!res.ok) return res;
      return { ok: true, model: res.data.model, apiKey: !!res.data.api_key_configured };
    }
    case "tabStatus": {
      if (tabId === undefined) return { ok: false, error: "bad_request", message: "tabStatus needs a tabId" };
      const key = countKey(tabId);
      return { ok: true, count: (await store.get(key))[key] || 0 };
    }
    default:
      return { ok: false, error: "bad_request", message: "unknown message type" };
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  // Only our own content scripts and popup can reach this listener (no externally_connectable).
  handle(msg, sender).then(sendResponse, (err) =>
    sendResponse({ ok: false, error: "extension_error", message: String((err && err.message) || err) })
  );
  return true; // async response
});

chrome.tabs.onRemoved.addListener((tabId) => {
  withSessions((state) => {
    delete state.tabs[tabId]; // an unadopted new-chat session; conversations stay
  });
  store.remove(countKey(tabId));
});

chrome.runtime.onStartup.addListener(() => pruneTabs());
chrome.runtime.onInstalled.addListener(() => pruneTabs());

// Tab-specific badge text is reset when the tab loads a new page; put the count back.
chrome.tabs.onUpdated.addListener((tabId, info) => {
  if (info.status === "complete") updateBadge(tabId);
});
