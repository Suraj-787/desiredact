// Popup: on/off switch (chrome.storage.local "enabled"), server status, this tab's count, and
// what the page's selectors find (for spotting a broken selector in extension/sites.js).

const $ = (id) => document.getElementById(id);
const REFRESH_MS = 2000;

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

function li(cls, mark, text) {
  const item = document.createElement("li");
  item.className = cls;
  const m = document.createElement("span");
  m.className = "mark";
  m.setAttribute("aria-hidden", "true");
  m.textContent = mark;
  item.append(m, document.createTextNode(text));
  return item;
}

async function renderToggle() {
  const { enabled } = await chrome.storage.local.get({ enabled: true });
  $("enabled").checked = enabled !== false;
  $("enabled-sub").textContent = enabled !== false
    ? "Messages are checked and redacted before sending."
    : "Off: messages are sent as typed. Replies are still restored.";
}

async function renderServer() {
  const res = await chrome.runtime.sendMessage({ type: "health" });
  const el = $("server");
  el.className = "status " + (res && res.ok ? "ok" : "bad");
  el.querySelector(".text").textContent = res && res.ok
    ? `Running · ${res.model}`
    : "Not running at localhost:8000";
  $("server-help").hidden = !!(res && res.ok);
}

async function renderTab() {
  const tab = await activeTab();
  const list = $("page");
  if (!tab) return;
  const status = await chrome.runtime.sendMessage({ type: "tabStatus", tabId: tab.id });
  const count = (status && status.count) || 0;
  $("count").textContent = String(count);
  $("count-label").textContent = count === 1 ? "value redacted" : "values redacted";

  let probe = null;
  try {
    probe = await chrome.tabs.sendMessage(tab.id, { type: "probe" });
  } catch (_) {
    /* no content script in this tab */
  }
  const items = [];
  if (!probe) {
    items.push(li("", "–", "Not a supported chat page. Open chatgpt.com or claude.ai (reload the tab if it was open before the extension was installed)."));
  } else {
    items.push(li("found", "✓", `${probe.site} page`));
    items.push(probe.composer ? li("found", "✓", "Message box found") : li("missing", "✗", "Message box not found: check sites.js"));
    items.push(probe.sendButton
      ? li("found", "✓", "Send button found")
      : li("", "–", "Send button not visible (normal while the box is empty)"));
    items.push(probe.userMessages
      ? li("found", "✓", `${probe.userMessages} of your messages found (kept as sent)`)
      : li("", "–", "None of your messages found yet"));
    items.push(li(probe.shown ? "found" : "", probe.shown ? "✓" : "–",
      probe.shown ? `${probe.shown} ${probe.shown === 1 ? "value" : "values"} shown in replies` : "No values shown in replies yet"));
    const split = probe.split || [];
    if (split.length) {
      const names = [...new Set(split)].slice(0, 4).join(", ");
      items.push(li("missing", "✗", `${split.length} ${split.length === 1 ? "token is" : "tokens are"} split across page elements and not restored: ${names}`));
    }
  }
  list.replaceChildren(...items);
}

function refresh() {
  return Promise.all([renderToggle(), renderServer(), renderTab()]).catch(() => {});
}

$("enabled").addEventListener("change", async (e) => {
  await chrome.storage.local.set({ enabled: e.target.checked });
  renderToggle();
});

refresh();
setInterval(refresh, REFRESH_MS);
