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
//   conversationPath  regex sources matched against the page's path; group 1 is the chat's id.
//                     A conversation keeps one server session (sessions.js). No match = a new
//                     chat that has no address yet.
//   conversation      the element holding the open chat (your messages and the replies). At
//                     send time the token numbers shown in it are reserved, so a chat the
//                     extension has no record of (opened before an update, or dropped by the
//                     200-chat cap) never reuses a number. Falls back to the whole page.
//   userMessage       one of *your own* messages. Tokens are restored for display everywhere on
//                     the page except inside these (they show what the site received) and
//                     inside anything editable. Replies are not located by selector at all:
//                     reply markup changes too often (ChatGPT changed it twice in Dec 2026).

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
      // chatgpt.com/c/<id>, and chats inside a project: /g/<project>/c/<id>
      conversationPath: ["^/(?:g/[^/]+/)?c/([A-Za-z0-9-]+)"],
      conversation: ["main"],
      // Dec 2026: the user's bubble is div.bg-user-message (data-message-author-role is gone).
      userMessage: [".bg-user-message", '[data-message-author-role="user"]'],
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
      conversationPath: ["^/chat/([A-Za-z0-9-]+)"], // claude.ai/chat/<uuid>
      conversation: ["main"],
      userMessage: ['[data-testid="user-message"]'],
    },
  };

  /** Site config for a hostname, or null. */
  function siteFor(hostname) {
    for (const [id, site] of Object.entries(SITES)) {
      if (site.hosts.some((h) => hostname === h || hostname.endsWith("." + h))) return { id, ...site };
    }
    return null;
  }

  /** "chatgpt:<id>" for a conversation's path, or null (new chat, settings ...). */
  function conversationKey(site, pathname) {
    for (const src of site.conversationPath || []) {
      const m = new RegExp(src).exec(pathname);
      if (m && m[1]) return `${site.id}:${m[1]}`;
    }
    return null;
  }

  const api = { SITES, siteFor, conversationKey };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.DesiRedactSites = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
