// Token helpers shared by the content script and the Node tests (tests/js/).
//
// findCandidates() finds text that *might* be a DesiRedact token in a rendered reply. It is
// deliberately broader than the server's matcher (desiredact/core/restore.py): the server
// decides what a candidate means, using the session's vault, so a label the extension does not
// know about still gets restored. Candidates the server does not know come back unchanged.
//
// Forms covered (the restore.py forms, as they appear in *rendered* text):
//   [PAN_1]  [ PAN_1 ]  [pan_1]  [PAN 1]  [PAN-1]  [PAN_01]  <PAN_1>  {PAN_1}  {{PAN_1}}
//   [BANK ACCOUNT_1]  and bare upper-case PAN_1, BANK_ACCOUNT_1.
// Bare lower-case (phone_1) and bare "PAN 1" are not candidates, as on the server. Unlike the
// server, a bare token right after an opening bracket ("[PAN_1" while a reply is still
// streaming) is not a candidate either: it is half of a bracketed token, wait for the rest.

(function (root) {
  "use strict";

  const OPEN = String.raw`(?:\\?\[|<|\{\{?)`;
  const CLOSE = String.raw`(?:\\?\]|>|\}\}?)`;
  const LABEL = String.raw`[A-Za-z]+(?:(?:[ _\-]|\\_)[A-Za-z]+)*`;
  const SEP = String.raw`(?:\s*(?:_|\\_|-)\s*|\s+)`;
  const BRACKETED = String.raw`${OPEN}\s*${LABEL}${SEP}\d{1,6}\s*${CLOSE}`;
  const BARE = String.raw`(?<![A-Za-z0-9_\\\[<{])[A-Z]+(?:(?:_|\\_)[A-Z]+)*(?:_|\\_)\d{1,6}(?![0-9A-Za-z])`;
  const CANDIDATE_SOURCE = `${BRACKETED}|${BARE}`;

  /** Token-shaped substrings of `text`, in order: [{start, end, text}]. */
  function findCandidates(text) {
    const out = [];
    if (!text) return out;
    const re = new RegExp(CANDIDATE_SOURCE, "g");
    let m;
    while ((m = re.exec(text)) !== null) {
      out.push({ start: m.index, end: m.index + m[0].length, text: m[0] });
    }
    return out;
  }

  /** Replace each candidate for which lookup(candidateText) returns a string. */
  function replaceCandidates(text, lookup) {
    const cands = findCandidates(text);
    if (!cands.length) return text;
    let out = "";
    let pos = 0;
    for (const c of cands) {
      const value = lookup(c.text);
      out += text.slice(pos, c.start) + (typeof value === "string" ? value : c.text);
      pos = c.end;
    }
    return out + text.slice(pos);
  }

  /** Whitespace-insensitive form used to check what ended up in the chat input box. */
  function normalizeForCompare(text) {
    return String(text || "")
      .replace(/[​-‍﻿]/g, "")
      .replace(/ /g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  /** Bracketed canonical tokens ([PAN_1]) in redacted text, for highlighting in the preview. */
  function splitOnTokens(text) {
    const parts = [];
    const re = /\[[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*_\d{1,6}\]/g;
    let pos = 0;
    let m;
    while ((m = re.exec(text)) !== null) {
      if (m.index > pos) parts.push({ text: text.slice(pos, m.index), token: false });
      parts.push({ text: m[0], token: true });
      pos = m.index + m[0].length;
    }
    if (pos < text.length) parts.push({ text: text.slice(pos), token: false });
    return parts;
  }

  const MAX_NUMBER = 99999; // the server's MAX_TAKEN
  const PARTS = /^(.*?)(?:\s*(?:_|\\_|-)\s*|\s+)(\d{1,6})$/;

  /**
   * Highest number per label among the token-shaped text in `text`: {PAN: 2, BANK_ACCOUNT: 1}.
   * Labels are normalised to the server's form (upper case, "_" between words); which labels
   * the server knows is checked later (background.js). Numbers above MAX_NUMBER are skipped.
   */
  function highestNumbers(text) {
    const out = {};
    for (const c of findCandidates(text)) {
      const inner = c.text.replace(/^(?:\\?\[|<|\{\{?)/, "").replace(/(?:\\?\]|>|\}\}?)$/, "").trim();
      const m = PARTS.exec(inner);
      if (!m) continue;
      const label = m[1].replace(/\\_/g, "_").replace(/[ \-_]+/g, "_").toUpperCase();
      const n = Number(m[2]);
      if (!label || n < 1 || n > MAX_NUMBER) continue;
      if (n > (out[label] || 0)) out[label] = n;
    }
    return out;
  }

  const api = { findCandidates, replaceCandidates, normalizeForCompare, splitOnTokens, highestNumbers };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.DesiRedactTokens = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
