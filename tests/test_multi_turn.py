"""Multi-turn: a restored reply, sent back as history, must redact to the first turn's tokens."""

import pytest

from desiredact.core.redact import redact
from desiredact.core.restore import restore, restore_with_report
from desiredact.core.vault import VaultStore

TURN_1 = (
    "my name is ritvik sharma. PAN ABCPK1234F, UPI ritvik@okhdfcbank, mobile +91 98765 43210, "
    "a/c no 50100234567890 (IFSC HDFC0001234), address 12 MG Road, Bengaluru 560001. "
    "Draft a refund request."
)
RAW = [
    "ritvik sharma", "Ritvik Sharma", "ABCPK1234F", "ritvik@okhdfcbank", "98765 43210",
    "50100234567890", "HDFC0001234", "560001",
]


@pytest.fixture
def store():
    return VaultStore()


def _tokens(entities):
    return {e.token for e in entities}


@pytest.mark.parametrize(
    "contact",
    [
        "You can call me on [PHONE_1].",
        pytest.param(
            "Reach me on [PHONE_1].",
            marks=pytest.mark.xfail(
                strict=True,
                reason="step 6: spaCy tags sentence-initial 'Reach' as PERSON and mints [PERSON_2]",
            ),
        ),
    ],
)
def test_restored_reply_redacts_to_same_tokens(store, contact):
    clean_1, ents_1 = redact(TURN_1, "s", store)
    first_tokens = _tokens(ents_1)
    assert first_tokens == {
        "[PERSON_1]", "[PAN_1]", "[UPI_1]", "[PHONE_1]", "[BANK_ACCOUNT_1]", "[IFSC_1]", "[PINCODE_1]",
    }

    # The LLM uses the tokens in new contexts: no "a/c" cue before the account and no address
    # words before the PIN, so on turn 2 only session recall can catch them.
    llm_reply = (
        "Dear Sir/Madam,\n\nI, [PERSON_1] (PAN [PAN_1]), request a refund of Rs 1,299 for order "
        "#4471. Please credit [BANK_ACCOUNT_1], IFSC [IFSC_1], or pay [UPI_1]. "
        f"{contact} Documents will be posted to [PINCODE_1].\n\nRegards,\n[PERSON_1]"
    )
    shown = restore(llm_reply, "s", store)
    for value in ("ritvik sharma", "ABCPK1234F", "50100234567890", "560001"):
        assert value in shown

    # Turn 2: the client sends the restored reply back as conversation history.
    clean_2, ents_2 = redact(shown, "s", store)
    assert clean_2 == llm_reply
    assert _tokens(ents_2) == first_tokens
    assert len(store.peek("s")) == len(first_tokens)  # no new tokens minted
    for raw in RAW:
        assert raw not in clean_2


def test_reformatted_values_in_history(store):
    redact(TURN_1, "s", store)
    history = "Ritvik Sharma's phone is 9876543210 and his account 50100234567890 is with HDFC."
    clean, entities = redact(history, "s", store)
    assert clean == "[PERSON_1]'s phone is [PHONE_1] and his account [BANK_ACCOUNT_1] is with HDFC."
    assert len(store.peek("s")) == 7


def test_three_turns_stay_stable(store):
    clean_1, _ = redact(TURN_1, "s", store)
    text = TURN_1
    for _ in range(3):
        clean, _ = redact(text, "s", store)
        assert clean == clean_1
        text = restore(clean, "s", store)
        assert text == TURN_1


def test_known_values_not_matched_inside_other_words(store):
    store.get("s").tokenize("PERSON", "Ram")
    store.get("s").tokenize("PIN_CODE", "560001")
    text = "Laptop with 8GB RAM and Rampur trip, 1560001 points, code 560001X, v560001"
    clean, _ = redact(text, "s", store)
    assert clean == text


def test_report_on_second_turn_reply(store):
    _, ents = redact(TURN_1, "s", store)
    report = restore_with_report("Refund to [UPI_1]; [PHONE_1] noted.", "s", store, expected=_tokens(ents))
    assert set(report.missing) == _tokens(ents) - {"[UPI_1]", "[PHONE_1]"}
    assert report.unknown == []


# --- session recall (unit) ------------------------------------------------------------

def test_recall_catches_context_free_values(store):
    redact("a/c no 50100234567890, pincode 560001", "s", store)
    clean, ents = redact("50100234567890 and 560001", "s", store)
    assert clean == "[BANK_ACCOUNT_1] and [PINCODE_1]"
    assert {e.score for e in ents} == {1.0}


def test_recall_case_rules(store):
    redact("PAN ABCPK1234F, my name is Ritvik Sharma", "s", store)
    clean, _ = redact("abcpk1234f / RITVIK SHARMA / Ritvik Sharma", "s", store)
    # PAN ignores case; PERSON is matched as typed or title-cased only
    assert clean.startswith("[PAN_1] / ")
    assert clean.endswith(" / [PERSON_1]")


def test_recall_respects_ids_and_emails(store):
    store.get("s").tokenize("IN_PHONE", "9876543210")
    store.get("s").tokenize("PERSON", "Ritvik")
    clean, _ = redact("pay 9876543210@ybl or mail ritvik@gmail.com", "s", store)
    assert clean == "pay [UPI_1] or mail [EMAIL_1]"


def test_recall_respects_entity_filter(store):
    redact("a/c no 50100234567890", "s", store)
    clean, _ = redact("50100234567890", "s", store, entities=["IN_PAN"])
    assert clean == "50100234567890"


def test_recall_beats_fresh_detection_type(store):
    # first seen as BANK_ACCOUNT; on turn 2 a phone cue is nearer, but the session already knows it
    redact("a/c no 9876543210", "s", store)
    clean, ents = redact("call 9876543210", "s", store)
    assert clean == "call [BANK_ACCOUNT_1]"
