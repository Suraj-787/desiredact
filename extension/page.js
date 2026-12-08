// Helpers shared by the content scripts (send.js, restore.js). Loaded after sites.js and
// tokens.js, in the extension's isolated world; the chat page cannot see these globals.

(function (root) {
  "use strict";

  const site = root.DesiRedactSites.siteFor(location.hostname);

  // Sessions follow the conversation (background.js, sessions.js). A new chat has no address
  // until its first message is sent; that message uses the tab's session. When the address
  // appears, the first message from it asks the conversation to adopt the tab's session. Only
  // within ADOPT_WINDOW_MS of a message actually sent from the new chat, so a cancelled draft
  // or a temporary chat (which never gets an address) cannot hand its session to an old chat
  // opened later.
  const ADOPT_WINDOW_MS = 60 * 1000;
  let newChatSentAt = 0;

  /** "chatgpt:<id>" for the open conversation, or null on a new chat. */
  function conversation() {
    return site ? root.DesiRedactSites.conversationKey(site, location.pathname) : null;
  }

  /** send.js: about to submit (before the site can change the address), and the outcome. */
  function noteSending() {
    if (!conversation()) newChatSentAt = Date.now();
  }
  function noteNotSent() {
    newChatSentAt = 0;
  }

  /** Message the background worker. Never throws: failures come back as {ok: false, ...}. */
  async function ask(msg) {
    if (msg.type === "redact" || msg.type === "restore") {
      const conv = conversation();
      const adopt = !!conv && newChatSentAt > 0 && Date.now() - newChatSentAt < ADOPT_WINDOW_MS;
      if (conv) newChatSentAt = 0; // only the first message from the new address adopts
      msg = { ...msg, conversation: conv, adopt };
    }
    if (!chrome.runtime || !chrome.runtime.id) {
      return {
        ok: false,
        error: "extension_reloaded",
        message: "DesiRedact was updated or reloaded. Reload this page to turn it back on.",
      };
    }
    try {
      const res = await chrome.runtime.sendMessage(msg);
      return res || { ok: false, error: "extension_error", message: "No answer from the extension." };
    } catch (err) {
      const reloaded = /context invalidated/i.test(String(err && err.message));
      return {
        ok: false,
        error: reloaded ? "extension_reloaded" : "extension_error",
        message: reloaded
          ? "DesiRedact was updated or reloaded. Reload this page to turn it back on."
          : `DesiRedact could not reach its background worker (${err && err.message}).`,
      };
    }
  }

  function isVisible(el) {
    return !!el && el.isConnected && el.getClientRects().length > 0;
  }

  /** First visible element matching any selector, in selector order. */
  function queryFirstVisible(selectors, scope) {
    for (const sel of selectors) {
      for (const el of (scope || document).querySelectorAll(sel)) {
        if (isVisible(el)) return el;
      }
    }
    return null;
  }

  /** Nearest ancestor-or-self of `node` matching any selector. */
  function closestAny(node, selectors) {
    const el = node && (node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement);
    return el ? el.closest(selectors.join(",")) : null;
  }

  const findComposer = () => (site ? queryFirstVisible(site.composer) : null);
  const findSendButton = () => (site ? queryFirstVisible(site.sendButton) : null);

  /** Resolve with fn()'s first truthy value, or null after timeoutMs. */
  function waitFor(fn, timeoutMs, intervalMs = 50) {
    return new Promise((resolve) => {
      const started = Date.now();
      (function poll() {
        const v = fn();
        if (v) return resolve(v);
        if (Date.now() - started >= timeoutMs) return resolve(null);
        setTimeout(poll, intervalMs);
      })();
    });
  }

  // Events between the content scripts. "redacted": the server issued tokens for this tab.
  const events = new EventTarget();

  root.DesiRedactPage = { site, ask, events, conversation, noteSending, noteNotSent, isVisible, queryFirstVisible, closestAny, findComposer, findSendButton, waitFor };
})(globalThis);
