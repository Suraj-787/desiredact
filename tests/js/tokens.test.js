// Unit tests for extension/tokens.js. Run: node --test tests/js/  (pytest runs them too).
const test = require("node:test");
const assert = require("node:assert/strict");
const T = require("../../extension/tokens.js");

const texts = (s) => T.findCandidates(s).map((c) => c.text);

test("finds every bracketed form the server restores", () => {
  for (const form of [
    "[PAN_1]", "[ PAN_1 ]", "[pan_1]", "[PAN 1]", "[PAN-1]", "[PAN_01]",
    "<PAN_1>", "{PAN_1}", "{{PAN_1}}", "[BANK ACCOUNT_1]", "[BANK_ACCOUNT_12]",
    "[VOTER_ID_2]", "\\[PAN\\_1\\]",
  ]) {
    assert.deepEqual(texts(`see ${form} here`), [form], form);
  }
});

test("finds bare upper-case tokens", () => {
  assert.deepEqual(texts("PAN_1 and BANK_ACCOUNT_2."), ["PAN_1", "BANK_ACCOUNT_2"]);
  assert.deepEqual(texts("(UPI_1)"), ["UPI_1"]);
  assert.deepEqual(texts("**PAN_1**"), ["PAN_1"]);
});

test("ignores near-misses the server also leaves alone", () => {
  for (const s of [
    "phone_1 = get()", "self.pan_1", "PAN 1", "PAN_", "[PAN_]", "[PAN_1", "PAN_1x",
    "xPAN_1", "Order 4471", "ritvik@okhdfcbank", "_PAN_1", "", "[PA",
  ]) {
    assert.deepEqual(texts(s), [], s);
  }
});

test("a half-streamed token is not a candidate until it is complete", () => {
  assert.deepEqual(texts("Your PAN is [PAN_"), []);
  assert.deepEqual(texts("Your PAN is [PAN_1"), []);
  assert.deepEqual(texts("Your PAN is [PAN_1]"), ["[PAN_1]"]);
});

test("candidate positions", () => {
  assert.deepEqual(T.findCandidates("a [PAN_1] b"), [{ start: 2, end: 9, text: "[PAN_1]" }]);
});

test("replaceCandidates keeps unknown candidates and surrounding text", () => {
  const values = { "[PAN_1]": "ABCPK1234F", "UPI_1": "ritvik@okhdfcbank" };
  const lookup = (t) => values[t];
  assert.equal(
    T.replaceCandidates("PAN **[PAN_1]**, UPI (UPI_1), other [PAN_9].", lookup),
    "PAN **ABCPK1234F**, UPI (ritvik@okhdfcbank), other [PAN_9]."
  );
  assert.equal(T.replaceCandidates("no tokens", lookup), "no tokens");
});

test("replaceCandidates never re-restores a value", () => {
  // A literal the user typed comes back from the server as "[PAN_1]"; it must stay as-is.
  const lookup = (t) => (t === "[LITERAL_1]" ? "[PAN_1]" : t === "[PAN_1]" ? "ABCPK1234F" : undefined);
  assert.equal(T.replaceCandidates("you typed [LITERAL_1]", lookup), "you typed [PAN_1]");
});

test("normalizeForCompare ignores whitespace, nbsp and zero-width characters", () => {
  assert.equal(T.normalizeForCompare(" a\n\nb  c​ "), "a b c");
  assert.equal(T.normalizeForCompare(null), "");
});

test("splitOnTokens marks canonical tokens", () => {
  assert.deepEqual(T.splitOnTokens("PAN [PAN_1], A/c [BANK_ACCOUNT_2]"), [
    { text: "PAN ", token: false },
    { text: "[PAN_1]", token: true },
    { text: ", A/c ", token: false },
    { text: "[BANK_ACCOUNT_2]", token: true },
  ]);
  assert.deepEqual(T.splitOnTokens(""), []);
});

test("highestNumbers: highest number per label, in the server's label form", () => {
  const { highestNumbers } = require("../../extension/tokens.js");
  assert.deepEqual(
    highestNumbers("My PAN is [PAN_1], then [PAN_3] and [ pan_2 ]; UPI_1 and [BANK ACCOUNT_2], <PHONE-4>"),
    { PAN: 3, UPI: 1, BANK_ACCOUNT: 2, PHONE: 4 }
  );
});

test("highestNumbers: skips zero, huge numbers and non-tokens", () => {
  const { highestNumbers } = require("../../extension/tokens.js");
  assert.deepEqual(highestNumbers("[PAN_0] [PAN_123456] Order 4471, [Your Name], ₹1,299"), {});
  assert.deepEqual(highestNumbers(""), {});
});
