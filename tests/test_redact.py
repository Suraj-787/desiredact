"""redact(): tokens in place of PII, session consistency, no raw values in output or logs."""

import logging
import uuid

import pytest

from desiredact.core.redact import redact
from desiredact.core.vault import VaultStore


@pytest.fixture
def store():
    return VaultStore()


def sid() -> str:
    return uuid.uuid4().hex


def test_claude_md_example(store, analyzer):
    text = "My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request"
    clean, entities = redact(text, "s", store)
    assert clean == "My PAN is [PAN_1] and UPI is [UPI_1], draft a refund request"
    assert [(e.entity_type, e.token) for e in entities] == [("IN_PAN", "[PAN_1]"), ("UPI_ID", "[UPI_1]")]


def test_positions(store):
    text = "Ritvik Sharma, mobile +91 98765 43210, a/c no 50100234567890"
    clean, entities = redact(text, "s", store)
    for e in entities:
        assert clean[e.clean_start : e.clean_end] == e.token
        assert store.peek("s").value(e.token) == text[e.start : e.end]


def test_repeated_value_same_token_in_one_message(store):
    clean, entities = redact("PAN ABCPK1234F, I repeat, PAN ABCPK1234F", "s", store)
    assert clean == "PAN [PAN_1], I repeat, PAN [PAN_1]"
    assert len(store.peek("s")) == 1


def test_same_token_across_turns_even_reformatted(store):
    redact("call me on +91 98765 43210", "s", store)
    clean, _ = redact("my number is 9876543210", "s", store)
    assert clean == "my number is [PHONE_1]"


def test_numbering_per_type(store):
    clean, _ = redact("PAN ABCPK1234F and PAN XYZPK9876Q, UPI anil@ybl", "s", store)
    assert clean == "PAN [PAN_1] and PAN [PAN_2], UPI [UPI_1]"


def test_sessions_independent(store):
    a, _ = redact("PAN ABCPK1234F", "a", store)
    b, _ = redact("PAN XYZPK9876Q", "b", store)
    assert a == b == "PAN [PAN_1]"


def test_no_pii_unchanged(store):
    text = "Booked a flight from Delhi to Chennai on 5th Jan for Rs 4,500"
    assert redact(text, "s", store) == (text, [])


def test_empty_text(store):
    assert redact("", "s", store) == ("", [])


def test_entity_subset(store):
    clean, _ = redact("PAN ABCPK1234F, UPI anil@ybl", "s", store, entities=["UPI_ID"])
    assert clean == "PAN ABCPK1234F, UPI [UPI_1]"


def test_full_message(store):
    text = (
        "Hi, I am Ritvik Sharma. PAN ABCPK1234F, UPI ritvik@okhdfcbank, mobile +91 98765 43210, "
        "a/c no 50100234567890 (IFSC HDFC0001234), Bengaluru 560001. Order #4471 for Rs 1,299."
    )
    clean, _ = redact(text, "s", store)
    assert clean == (
        "Hi, I am [PERSON_1]. PAN [PAN_1], UPI [UPI_1], mobile [PHONE_1], "
        "a/c no [BANK_ACCOUNT_1] (IFSC [IFSC_1]), Bengaluru [PINCODE_1]. Order #4471 for Rs 1,299."
    )


RAW = ["ABCPK1234F", "ritvik@okhdfcbank", "98765 43210", "Ritvik"]


def test_records_and_logs_hold_no_raw_values(store, caplog):
    text = "I am Ritvik Sharma, PAN ABCPK1234F, UPI ritvik@okhdfcbank, mobile +91 98765 43210"
    with caplog.at_level(logging.DEBUG, logger="desiredact"):
        _, entities = redact(text, sid(), store)
    dumped = repr([e.to_dict() for e in entities]) + caplog.text
    assert caplog.records  # debug logging did run
    for raw in RAW:
        assert raw not in dumped


def test_no_raw_values_in_any_logger_at_debug(store, caplog):
    """Root at DEBUG: Presidio's own loggers (context enhancer) must not leak the text either."""
    text = "I am Ritvik Sharma, PAN ABCPK1234F, UPI ritvik@okhdfcbank, mobile +91 98765 43210"
    caplog.set_level(logging.DEBUG)
    redact(text, sid(), store)
    assert caplog.records
    for raw in RAW + ["abcpk1234f", "sharma"]:
        assert raw not in caplog.text
