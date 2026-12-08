// ALL site-specific CSS selectors live here and only here (CLAUDE.md). Chat UIs change often.
//
// When something stops working on a site:
//   1. Open the site, right-click the message box / send button / a reply -> Inspect.
//   2. Find an attribute that looks stable (data-testid, aria-label, id) and add a selector to
//      the front of the matching list below. Keep the old ones: the first one that matches wins.
//   3. chrome://extensions -> DesiRedact -> reload, then reload the chat tab.
//   4. The popup's "This page" section shows which parts were found. Re-run
//      docs/extension_checklist.md.
//
// Keys per site:
//   composer          the message box (contenteditable or textarea). Only visible matches count.
//   sendButton        the button that sends the message (not the stop or voice button).
//   assistantMessage  one assistant reply; tokens inside it are restored for display.

(function (root) {
  "use strict";

  const SITES = {
    chatgpt: {
      name: "ChatGPT",
      hosts: ["chatgpt.com", "chat.openai.com"],
      composer: [
        '#prompt-textarea[contenteditable="true"]',
        'form div.ProseMirror[contenteditable="true"]',
        "textarea#prompt-textarea",
      ],
      sendButton: [
        'button[data-testid="send-button"]',
        "button#composer-submit-button",
        'button[aria-label="Send prompt"]',
      ],
      // Dec 2026: no data-message-author-role any more. Each turn is a div[data-turn-key]; user
      // turns contain .bg-user-message. The email/letter "writing block" is a read-only
      // ProseMirror view inside the turn (restore.js explains why that is safe).
      assistantMessage: [
        "div[data-turn-key]:not(:has(.bg-user-message))",
        '[data-testid="chatgpt-writing-block"]',
        '[data-message-author-role="assistant"]',
      ],
    },
    claude: {
      name: "Claude",
      hosts: ["claude.ai"],
      composer: [
        'div[contenteditable="true"][data-testid="chat-input"]',
        'div[contenteditable="true"][aria-label="Write your prompt to Claude"]',
        'fieldset div.ProseMirror[contenteditable="true"]',
        'div.ProseMirror[contenteditable="true"]',
      ],
      sendButton: [
        'button[aria-label="Send message"]',
        'button[aria-label="Send Message"]',
        'button[data-testid="send-button"]',
      ],
      assistantMessage: [".font-claude-response", ".font-claude-message", "div[data-is-streaming]"],
    },
  };

  /** Site config for a hostname, or null. */
  function siteFor(hostname) {
    for (const [id, site] of Object.entries(SITES)) {
      if (site.hosts.some((h) => hostname === h || hostname.endsWith("." + h))) return { id, ...site };
    }
    return null;
  }

  const api = { SITES, siteFor };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.DesiRedactSites = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
