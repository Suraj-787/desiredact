"""Token-shaped text typed by the user is escaped at redact time and comes back verbatim."""

import pytest

from desiredact.core.redact import redact
from desiredact.core.restore import restore
from desiredact.core.vault import VaultStore

PAN = "ABCPK1234F"


@pytest.fixture
def store():
    return VaultStore()


def test_literal_not_replaced_by_real_value_from_earlier_turn(store):
    redact(f"My PAN is {PAN}", "s", store)  # session now has [PAN_1] = real PAN
    clean, entities = redact("What does [PAN_1] mean in your last answer?", "s", store)
    assert clean == "What does [LITERAL_1] mean in your last answer?"
    assert [e.entity_type for e in entities] == ["LITERAL"]
    reply = "[LITERAL_1] is a placeholder that stands for your PAN."
    assert restore(reply, "s", store) == "[PAN_1] is a placeholder that stands for your PAN."
    assert PAN not in restore(reply, "s", store)


def test_literal_and_real_value_in_same_message(store):
    clean, _ = redact(f"My PAN is {PAN}; the form template says [PAN_1]", "s", store)
    assert clean == "My PAN is [PAN_1]; the form template says [LITERAL_1]"
    reply = "Replace [LITERAL_1] with [PAN_1]."
    assert restore(reply, "s", store) == f"Replace [PAN_1] with {PAN}."


def test_literal_typed_before_any_real_value(store):
    clean, _ = redact("Fill [PAN_1] here", "s", store)
    assert clean == "Fill [LITERAL_1] here"
    redact(f"PAN {PAN}", "s", store)  # real PAN now becomes [PAN_1] too
    assert restore("Fill [LITERAL_1] with [PAN_1]", "s", store) == f"Fill [PAN_1] with {PAN}"


@pytest.mark.parametrize(
    "literal",
    ["[PAN_1]", "[ pan_1 ]", "[PAN 1]", "PAN_1", r"\[PAN\_1\]", "{{PHONE_2}}", "<UPI_3>", "[LITERAL_1]"],
)
def test_all_restorable_forms_are_escaped(store, literal):
    store.get("s").tokenize("IN_PAN", PAN)
    clean, entities = redact(f"see {literal} here", "s", store)
    assert clean == "see [LITERAL_1] here"
    assert [e.entity_type for e in entities] == ["LITERAL"]
    assert restore(clean, "s", store) == f"see {literal} here"


@pytest.mark.parametrize(
    "text",
    ["[NAME]", "PAN 1", "[FOO_1]", "Step_1", "PAN_1x", "COMPANY_PAN_1", "[PAN]", "phone_1 = 3"],
)
def test_non_token_text_not_escaped(store, text):
    # restore() could never match these, so there is nothing to escape
    assert redact(text, "s", store) == (text, [])


def test_same_literal_same_token(store):
    clean, _ = redact("[PAN_1] and again [PAN_1]", "s", store)
    assert clean == "[LITERAL_1] and again [LITERAL_1]"


def test_reformatted_literal_placeholder_still_restores_literal(store):
    store.get("s").tokenize("IN_PAN", PAN)
    clean, _ = redact("explain [PAN_1]", "s", store)
    assert restore("LITERAL_1 is a token", "s", store) == "[PAN_1] is a token"


def test_round_trip_with_literals_and_pii(store):
    text = f"PAN {PAN}, ref PAN_1 and [UPI_2], mail ritvik@gmail.com"
    clean, _ = redact(text, "s", store)
    assert clean == "PAN [PAN_1], ref [LITERAL_1] and [LITERAL_2], mail [EMAIL_1]"
    assert restore(clean, "s", store) == text
