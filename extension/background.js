// DesiRedact background service worker.
//
// The content script runs in the chat page's origin, where CORS blocks calls to localhost, so
// every server call goes through here. Messages (chrome.runtime.sendMessage):
//
//   {type: "redact",  text}   -> {ok, text, tokens, types, count}   (session = sender's tab)
//   {type: "restore", text}   -> {ok, text, changed}                  (session = sender's tab)
//   {type: "sent",    count}  -> {ok}          adds to the tab's "values redacted" count
//   {type: "health"}          -> {ok, model, apiKey} or {ok: false, ...}
//   {type: "tabStatus", tabId}-> {ok, count, hasSession}              (popup)
//
// Failures come back as {ok: false, error, message}: error is "server_down" (nothing listening,
// or timeout) or "server_error" (the server answered with an error).
//
// Privacy: message text is never logged or stored. chrome.storage.local holds only the
// per-tab session id (random, no PII) and count. It is kept in storage.local, not
// storage.session, because Chrome clears storage.session whenever the extension is reloaded,
// which gave open tabs a new session whose vault could not restore their earlier replies.
// Entries of tabs that no longer exist are dropped at browser start and on install/reload.

const SERVER = "http://localhost:8000";
const REDACT_TIMEOUT_MS = 15000; // the first call after server start loads spaCy
const RESTORE_TIMEOUT_MS = 8000;
const HEALTH_TIMEOUT_MS = 2000;

const sidKey = (tabId) => `sid:${tabId}`;
const countKey = (tabId) => `count:${tabId}`;

const store = chrome.storage.local;
const sidPromises = new Map(); // tabId -> Promise<sid>; one creation per tab even under concurrency

function sessionFor(tabId) {
  // Several lookups arrive at once when a page with old replies loads; without the shared
  // promise each would see "no id yet" and create its own, splitting the tab across sessions.
  if (!sidPromises.has(tabId)) {
    const key = sidKey(tabId);
    sidPromises.set(
      tabId,
      (async () => {
        const stored = await store.get(key);
        if (stored[key]) return stored[key];
        const sid = `tab-${crypto.randomUUID()}`;
        await store.set({ [key]: sid });
        return sid;
      })().catch((err) => {
        sidPromises.delete(tabId);
        throw err;
      })
    );
  }
  return sidPromises.get(tabId);
}

/** Drop session ids and counts of tabs that no longer exist (tab ids restart with the browser). */
async function pruneTabs() {
  const live = new Set((await chrome.tabs.query({})).map((t) => t.id));
  const stale = Object.keys(await store.get(null)).filter((k) => {
    const m = /^(?:sid|count):(\d+)$/.exec(k);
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
      const sid = await sessionFor(tabId);
      const res = await call("POST", "/redact", { session_id: sid, text: String(msg.text) }, REDACT_TIMEOUT_MS);
      if (!res.ok) return res;
      const entities = res.data.entities || [];
      return {
        ok: true,
        text: res.data.text,
        tokens: res.data.tokens || [],
        types: entities.map((e) => e.entity_type),
        count: entities.length,
      };
    }
    case "restore": {
      if (tabId === undefined) return { ok: false, error: "bad_request", message: "restore needs a tab" };
      const sid = await sessionFor(tabId);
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
      const got = await store.get([countKey(tabId), sidKey(tabId)]);
      return { ok: true, count: got[countKey(tabId)] || 0, hasSession: !!got[sidKey(tabId)] };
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
  sidPromises.delete(tabId);
  store.remove([sidKey(tabId), countKey(tabId)]);
});

chrome.runtime.onStartup.addListener(() => pruneTabs());
chrome.runtime.onInstalled.addListener(() => pruneTabs());

// Tab-specific badge text is reset when the tab loads a new page; put the count back.
chrome.tabs.onUpdated.addListener((tabId, info) => {
  if (info.status === "complete") updateBadge(tabId);
});
