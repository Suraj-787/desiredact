// Helpers shared by the content scripts (send.js, restore.js). Loaded after sites.js and
// tokens.js, in the extension's isolated world; the chat page cannot see these globals.

(function (root) {
  "use strict";

  const site = root.DesiRedactSites.siteFor(location.hostname);

  /** Message the background worker. Never throws: failures come back as {ok: false, ...}. */
  async function ask(msg) {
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

  // The popup asks what this page's selectors find (see extension/sites.js).
  if (site) {
    chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
      if (!msg || msg.type !== "probe") return;
      sendResponse({
        site: site.name,
        composer: !!findComposer(),
        sendButton: !!findSendButton(),
        replies: document.querySelectorAll(site.assistantMessage.join(",")).length,
      });
    });
  }

  root.DesiRedactPage = { site, ask, events, isVisible, queryFirstVisible, closestAny, findComposer, findSendButton, waitFor };
})(globalThis);
