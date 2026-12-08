// Shape checks for extension/sites.js (the selectors themselves are tested by hand:
// docs/extension_checklist.md).
const test = require("node:test");
const assert = require("node:assert/strict");
const { SITES, siteFor } = require("../../extension/sites.js");

test("every site has non-empty selector lists", () => {
  for (const [id, site] of Object.entries(SITES)) {
    for (const key of ["composer", "sendButton", "conversation", "userMessage"]) {
      assert.ok(Array.isArray(site[key]) && site[key].length > 0, `${id}.${key}`);
      for (const sel of site[key]) assert.equal(typeof sel, "string", `${id}.${key}`);
    }
  }
});

test("siteFor matches hosts and subdomains only", () => {
  assert.equal(siteFor("chatgpt.com").id, "chatgpt");
  assert.equal(siteFor("claude.ai").id, "claude");
  assert.equal(siteFor("www.claude.ai").id, "claude");
  assert.equal(siteFor("notclaude.ai"), null);
  assert.equal(siteFor("example.com"), null);
});

test("every content-script host is in the manifest and vice versa", () => {
  const manifest = require("../../extension/manifest.json");
  const matches = new Set((manifest.content_scripts || []).flatMap((c) => c.matches));
  for (const site of Object.values(SITES)) {
    for (const host of site.hosts) assert.ok(matches.has(`https://${host}/*`), host);
  }
  for (const m of matches) {
    const host = new URL(m.replace("/*", "/")).hostname;
    assert.ok(siteFor(host), m);
  }
});

test("content scripts load the shared helpers first", () => {
  const manifest = require("../../extension/manifest.json");
  for (const cs of manifest.content_scripts) {
    assert.deepEqual(cs.js.slice(0, 3), ["sites.js", "tokens.js", "page.js"]);
  }
});
