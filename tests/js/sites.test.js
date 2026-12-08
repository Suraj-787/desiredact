// Shape checks for extension/sites.js (the selectors themselves are tested by hand:
// docs/extension_checklist.md).
const test = require("node:test");
const assert = require("node:assert/strict");
const { SITES, siteFor } = require("../../extension/sites.js");

test("every site has non-empty selector lists", () => {
  for (const [id, site] of Object.entries(SITES)) {
    for (const key of ["composer", "sendButton", "assistantMessage"]) {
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
