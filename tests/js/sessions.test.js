// Unit tests for extension/sessions.js and sites.js conversationKey.
const test = require("node:test");
const assert = require("node:assert/strict");
const S = require("../../extension/sessions.js");
const { SITES, siteFor, conversationKey } = require("../../extension/sites.js");

function ids() {
  let n = 0;
  return () => `s${++n}`;
}

const at = (state, opts) => S.resolve(state, { now: 1000, adopt: false, ...opts });

test("conversationKey reads the chat id from the address", () => {
  const gpt = siteFor("chatgpt.com");
  const claude = siteFor("claude.ai");
  assert.equal(conversationKey(gpt, "/c/6751a2b3-0c1d-8000-9e2f-1234abcd5678"), "chatgpt:6751a2b3-0c1d-8000-9e2f-1234abcd5678");
  assert.equal(conversationKey(gpt, "/g/g-p-abc123/c/xyz-1"), "chatgpt:xyz-1");
  assert.equal(conversationKey(gpt, "/"), null);
  assert.equal(conversationKey(gpt, "/gpts"), null);
  assert.equal(conversationKey(claude, "/chat/0b9f3c2e-1111-2222-3333-444455556666"), "claude:0b9f3c2e-1111-2222-3333-444455556666");
  assert.equal(conversationKey(claude, "/new"), null);
  for (const site of Object.values(SITES)) assert.ok(site.conversationPath.length > 0);
});

test("a new chat uses the tab's session; its address adopts it", () => {
  const state = S.emptyState();
  const newId = ids();
  const tabEntry = at(state, { tabId: 7, conversation: null, newId });
  assert.equal(tabEntry.sid, "s1");
  S.record(tabEntry, ["[PAN_1]", "[UPI_1]"]);
  const conv = at(state, { tabId: 7, conversation: "chatgpt:a", adopt: true, newId });
  assert.equal(conv.sid, "s1");
  assert.deepEqual(conv.taken, { PAN: 1, UPI: 1 });
  assert.equal(state.tabs[7], undefined, "the tab gets a fresh session for its next new chat");
  // the next new chat in the same tab does not share the first chat's session
  assert.equal(at(state, { tabId: 7, conversation: null, newId }).sid, "s2");
});

test("without adopt, an unknown conversation gets its own session", () => {
  const state = S.emptyState();
  const newId = ids();
  at(state, { tabId: 7, conversation: null, newId });
  const conv = at(state, { tabId: 7, conversation: "chatgpt:old", newId });
  assert.equal(conv.sid, "s2");
  assert.ok(state.tabs[7], "the tab session is left alone");
});

test("adopt is ignored for a conversation that already has a session", () => {
  const state = S.emptyState();
  const newId = ids();
  const a = at(state, { tabId: 1, conversation: "chatgpt:a", newId });
  at(state, { tabId: 2, conversation: null, newId });
  assert.equal(at(state, { tabId: 2, conversation: "chatgpt:a", adopt: true, newId }).sid, a.sid);
  assert.ok(state.tabs[2]);
});

test("the same chat in two tabs shares one session; different chats never do", () => {
  const state = S.emptyState();
  const newId = ids();
  const tab1 = at(state, { tabId: 1, conversation: "claude:x", newId });
  const tab2 = at(state, { tabId: 2, conversation: "claude:x", newId });
  assert.equal(tab1.sid, tab2.sid);
  const other = at(state, { tabId: 1, conversation: "claude:y", newId });
  assert.notEqual(other.sid, tab1.sid);
  assert.notEqual(at(state, { tabId: 3, conversation: "chatgpt:x", newId }).sid, tab1.sid, "site is part of the key");
});

test("record keeps the highest number per label and ignores non-tokens", () => {
  const entry = { sid: "s", taken: {} };
  S.record(entry, ["[PAN_2]", "[PAN_1]", "[BANK_ACCOUNT_3]", "[VOTER_ID_1]", "PAN_9", "[pan_4]", "nonsense"]);
  assert.deepEqual(entry.taken, { PAN: 2, BANK_ACCOUNT: 3, VOTER_ID: 1 });
  S.record(entry, ["[PAN_1]"]);
  assert.equal(entry.taken.PAN, 2, "never goes down");
});

test("recordFor finds the entry by session id, also after adoption", () => {
  const state = S.emptyState();
  const newId = ids();
  const sid = at(state, { tabId: 4, conversation: null, newId }).sid;
  at(state, { tabId: 4, conversation: "chatgpt:new", adopt: true, newId }); // adopted meanwhile
  S.recordFor(state, sid, ["[UPI_2]"]);
  assert.deepEqual(state.conversations["chatgpt:new"].taken, { UPI: 2 });
  assert.equal(S.recordFor(state, "gone", ["[PAN_1]"]), null);
});

test("at most MAX_CONVERSATIONS are kept, least recently used dropped first", () => {
  const state = S.emptyState();
  const newId = ids();
  const cap = S.MAX_CONVERSATIONS;
  assert.equal(cap, 200);
  for (let i = 0; i < cap; i++) S.resolve(state, { tabId: 1, conversation: `c:${i}`, now: i, newId });
  S.resolve(state, { tabId: 1, conversation: "c:0", now: 10_000, newId }); // c:0 used again
  S.resolve(state, { tabId: 1, conversation: "c:new", now: 10_001, newId });
  const keys = Object.keys(state.conversations);
  assert.equal(keys.length, cap);
  assert.ok(keys.includes("c:0"), "recently used is kept");
  assert.ok(!keys.includes("c:1"), "least recently used is dropped");
  assert.ok(keys.includes("c:new"));
});

test("pruneTabs drops closed tabs only", () => {
  const state = S.emptyState();
  const newId = ids();
  at(state, { tabId: 1, conversation: null, newId });
  at(state, { tabId: 2, conversation: null, newId });
  at(state, { tabId: 1, conversation: "c:a", newId });
  assert.deepEqual(S.pruneTabs(state, [2]), ["1"]);
  assert.ok(state.tabs[2] && state.conversations["c:a"]);
});

test("stored state holds only ids, keys, numbers and times", () => {
  const state = S.emptyState();
  const newId = ids();
  const e = at(state, { tabId: 1, conversation: "chatgpt:a", newId });
  S.record(e, ["[PAN_1]", "[UPI_2]"]);
  at(state, { tabId: 2, conversation: null, newId });
  const json = JSON.stringify(state);
  assert.deepEqual(JSON.parse(json), {
    conversations: { "chatgpt:a": { sid: "s1", taken: { PAN: 1, UPI: 2 }, used: 1000 } },
    tabs: { 2: { sid: "s2", taken: {} } },
  });
});

test("load tolerates missing or broken storage", () => {
  assert.deepEqual(S.load(undefined), S.emptyState());
  assert.deepEqual(S.load("junk"), S.emptyState());
  assert.deepEqual(S.load({ conversations: { a: { sid: "x", taken: {} } } }).tabs, {});
});

test("raise keeps known labels and sane numbers only, never lowers", () => {
  const entry = { sid: "s", taken: { PAN: 5 } };
  S.raise(entry, { PAN: 2, UPI: 3, COVID: 19, EMAIL: 0, PHONE: 100000, CARD: 1.5, IFSC: "4" }, new Set(["PAN", "UPI", "EMAIL", "PHONE", "CARD", "IFSC"]));
  assert.deepEqual(entry.taken, { PAN: 5, UPI: 3 });
  S.raise(entry, null, new Set(["PAN"]));
  S.raise(entry, { PAN: 9 }, null); // labels unknown: nothing raised
  assert.deepEqual(entry.taken, { PAN: 5, UPI: 3 });
});
