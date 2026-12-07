"""StreamRestorer: tokens split across chunks at every position restore like restore()."""

import random

import pytest

from desiredact.core.restore import restore, restore_with_report
from desiredact.core.stream import StreamRestorer
from desiredact.core.vault import VaultStore

# Synthetic values. Ten PANs so that [PAN_10] exists and "PAN_1" + "0" matters.
PANS = [f"ABCPK{1230 + i}F" for i in range(10)]


@pytest.fixture
def store():
    s = VaultStore()
    v = s.get("s")
    for pan in PANS:
        v.tokenize("IN_PAN", pan)
    v.tokenize("UPI_ID", "ritvik@okhdfcbank")
    v.tokenize("IN_PHONE", "+91 98765 43210")
    v.tokenize("BANK_ACCOUNT", "50100234567890")
    v.tokenize("PERSON", "Ritvik Sharma")
    v.tokenize("LITERAL", "[PAN_1]")  # the user typed a literal token
    return s


TEXTS = [
    "Your PAN is [PAN_1] and UPI [UPI_1].",
    "[PAN_1][PAN_10]PAN_1 PAN_10.",
    "Escaped \\[PAN\\_1\\] and <UPI_1> and {{PHONE_1}} and {PHONE_1}} and [ bank account 1 ].",
    "[BANK-ACCOUNT-01], [Bank_Account_1], BANK\\_ACCOUNT\\_1 and BANK_ACCOUNT_1",
    "bare PAN_1, PAN\\_1; not pan_1 phone_1 self.pan_1 xPAN_1 PAN_1x 1PAN_1 \\PAN_1",
    "unknown [PAN_99] [FOO_1] [PERSON_2]; half [PA and PAN_ and PAN_1_2",
    "Dear [PERSON_1],\n```python\npan = \"[PAN_1]\"  # PAN_2\n```\n**[UPI_1]** (PHONE_1)",
    "you typed [LITERAL_1] literally",
    "call PHONE_1",  # bare token at the very end
    "ends with [PAN_1",  # never closed
    "ends with a backslash \\",
    "ends with {{PAN_1}",
    "PAN_1",
    "no tokens at all, just text.",
    "",
]


def stream(store, chunks):
    r = StreamRestorer("s", store)
    return "".join(r.feed(c) for c in chunks) + r.flush()


@pytest.mark.parametrize("text", TEXTS)
def test_every_two_way_split(store, text):
    expected = restore(text, "s", store)
    for i in range(len(text) + 1):
        assert stream(store, [text[:i], text[i:]]) == expected, f"split at {i}: {text[:i]!r} | {text[i:]!r}"


@pytest.mark.parametrize("text", TEXTS)
def test_char_by_char(store, text):
    assert stream(store, list(text)) == restore(text, "s", store)


@pytest.mark.parametrize("text", [t for t in TEXTS if 0 < len(t) <= 40])
def test_every_three_way_split(store, text):
    expected = restore(text, "s", store)
    for i in range(len(text) + 1):
        for j in range(i, len(text) + 1):
            assert stream(store, [text[:i], text[i:j], text[j:]]) == expected


def test_random_chunkings_of_all_texts(store):
    text = " ".join(TEXTS)
    expected = restore(text, "s", store)
    rng = random.Random(7)
    for _ in range(300):
        cuts = sorted(rng.sample(range(1, len(text)), rng.randint(1, 40)))
        chunks = [text[a:b] for a, b in zip([0] + cuts, cuts + [len(text)])]
        assert stream(store, chunks) == expected


def test_holds_only_what_could_be_a_token(store):
    r = StreamRestorer("s", store)
    assert r.feed("Your PAN is [PA") == "Your PAN is "
    assert r.held == 3
    assert r.feed("N_1] ok") == "ABCPK1230F ok"
    assert r.held == 0
    assert r.feed("plain text.") == "plain text."
    assert r.feed(" my PAN") == " my "  # 'PAN' may still become PAN_1
    assert r.feed(" card") == "PAN card"
    assert r.feed(" PAN_1") == " "  # complete, but PAN_10 is possible
    assert r.feed("0!") == "ABCPK1239F!"
    assert r.flush() == ""


def test_flush_restores_held_token(store):
    r = StreamRestorer("s", store)
    assert r.feed("call PHONE_1") == "call "
    assert r.flush() == "+91 98765 43210"


def test_unknown_session_passes_through_immediately():
    r = StreamRestorer("nobody", VaultStore())
    assert r.feed("[PA") == "[PA"
    assert r.feed("N_1]") == "N_1]"
    assert r.flush() == ""


def test_report_matches_non_streaming(store):
    text = "[PAN_1] and PHONE_1 but [PAN_99]"
    r = StreamRestorer("s", store)
    for c in text:
        r.feed(c)
    r.flush()
    expected = ["[PAN_1]", "[UPI_1]"]
    assert r.report(expected) == restore_with_report(text, "s", store, expected=expected)
    assert r.report(expected).missing == ["[UPI_1]"]
    assert r.report(expected).unknown == ["[PAN_99]"]
