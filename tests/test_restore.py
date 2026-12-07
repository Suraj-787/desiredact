"""restore(): tolerant token matching, round trips, session isolation (all synthetic values)."""

import logging

import pytest

from desiredact.core.redact import redact
from desiredact.core.restore import restore, restore_with_report
from desiredact.core.vault import VaultStore

PAN = "ABCPK1234F"
UPI = "ritvik@okhdfcbank"
ACC = "50100234567890"


@pytest.fixture
def store():
    s = VaultStore()
    v = s.get("s")
    v.tokenize("IN_PAN", PAN)  # [PAN_1]
    v.tokenize("UPI_ID", UPI)  # [UPI_1]
    v.tokenize("BANK_ACCOUNT", ACC)  # [BANK_ACCOUNT_1]
    return s


# --- token variants ------------------------------------------------------------------

@pytest.mark.parametrize(
    "variant",
    [
        "[PAN_1]", "[ PAN_1 ]", "[pan_1]", "[Pan_1]", "[PAN 1]", "[PAN-1]", "[PAN _ 1]",
        "[PAN_01]", "<PAN_1>", "{PAN_1}", "{{PAN_1}}", "{{ PAN_1 }}", r"\[PAN\_1\]",
        "PAN_1", r"PAN\_1",
    ],
)
def test_variants(store, variant):
    assert restore(f"Your PAN is {variant}.", "s", store) == f"Your PAN is {PAN}."


@pytest.mark.parametrize(
    "variant", ["[BANK_ACCOUNT_1]", "[BANK ACCOUNT_1]", "[bank-account-1]", "BANK_ACCOUNT_1", "[Bank Account 1]"]
)
def test_multiword_label_variants(store, variant):
    assert restore(f"a/c {variant}", "s", store) == f"a/c {ACC}"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("(PAN_1)", f"({PAN})"),  # parentheses are kept
        ("**[PAN_1]**", f"**{PAN}**"),
        ("`[UPI_1]`", f"`{UPI}`"),
        ("[PAN_1],[UPI_1]", f"{PAN},{UPI}"),
        ("PAN_1's status", f"{PAN}'s status"),
        ('"PAN_1"', f'"{PAN}"'),
    ],
)
def test_surroundings_kept(store, text, expected):
    assert restore(text, "s", store) == expected


def test_repeated_and_reordered(store):
    text = "Pay [UPI_1]. PAN: [PAN_1]. Again, PAN [PAN_1] and UPI UPI_1."
    assert restore(text, "s", store) == f"Pay {UPI}. PAN: {PAN}. Again, PAN {PAN} and UPI {UPI}."


# --- left alone --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "[PAN_9]",  # unknown number
        "[PAN_12]",
        "PAN_12",
        "[FOO_1]",  # unknown label
        "[PHONE_1]",  # label not used in this session
        "PAN 1",  # bare without underscore
        "PAN-1",
        "XPAN_1",  # part of a longer word
        "COMPANY_PAN_1",
        "PAN_1x",
        "pan_1",  # bare lower-case: likely an identifier
        "Pan_1",
        "Step 1: open the PAN card page",
        "",
    ],
)
def test_left_alone(store, text):
    assert restore(text, "s", store) == text


def test_restored_value_not_restored_again():
    s = VaultStore()
    s.get("s").tokenize("PERSON", "PAN_1 Kumar")  # pathological value that looks like a token
    s.get("s").tokenize("IN_PAN", PAN)
    assert restore("[PERSON_1] / [PAN_1]", "s", s) == f"PAN_1 Kumar / {PAN}"


# --- sessions ---------------------------------------------------------------------------

def test_sessions_isolated():
    s = VaultStore()
    s.get("a").tokenize("IN_PAN", PAN)
    s.get("b").tokenize("IN_PAN", "XYZPK9876Q")
    assert restore("[PAN_1]", "a", s) == PAN
    assert restore("[PAN_1]", "b", s) == "XYZPK9876Q"


def test_unknown_session_unchanged_and_not_created():
    s = VaultStore()
    assert restore("[PAN_1]", "nope", s) == "[PAN_1]"
    assert len(s) == 0


def test_report_restored(store):
    report = restore_with_report("[UPI_1] then PAN_1 then [PAN_9], again [UPI_1]", "s", store)
    assert report.text == f"{UPI} then {PAN} then [PAN_9], again {UPI}"
    assert report.restored == ["[UPI_1]", "[PAN_1]"]  # unique, in order of appearance


def test_report_missing_defaults_to_whole_session(store):
    report = restore_with_report("Only [PAN_1] survived", "s", store)
    assert report.missing == ["[UPI_1]", "[BANK_ACCOUNT_1]"]


def test_report_missing_against_expected(store):
    report = restore_with_report("Only [PAN_1] survived", "s", store, expected=["[PAN_1]", "[UPI_1]"])
    assert report.missing == ["[UPI_1]"]


def test_report_nothing_missing(store):
    report = restore_with_report("[UPI_1] / [ pan_1 ]", "s", store, expected=["[PAN_1]", "[UPI_1]"])
    assert report.missing == [] and report.unknown == []


def test_report_unknown(store):
    reply = "[PAN_9], PHONE_1, [phone 2], [FOO_1], [ORDER_ID_7], [PAN_1], [UPI_1], [FOO_1]"
    report = restore_with_report(reply, "s", store)
    # unknown: not in the vault; [PAN_1] / [UPI_1] are restored; duplicates reported once
    assert report.unknown == ["[PAN_9]", "[PHONE_1]", "[PHONE_2]", "[FOO_1]", "[ORDER_ID_7]"]
    assert report.restored == ["[PAN_1]", "[UPI_1]"]
    assert "[PAN_9]" in report.text and "[FOO_1]" in report.text  # left unchanged


@pytest.mark.parametrize("text", ["[NAME]", "phone_1 = 3", "PAN 1", "[Foo_1]", "Step 1"])
def test_report_not_unknown(store, text):
    assert restore_with_report(text, "s", store).unknown == []


def test_report_unknown_session():
    report = restore_with_report("[PAN_1] and [UPI_2]", "gone", VaultStore(), expected=["[PAN_1]"])
    assert report.text == "[PAN_1] and [UPI_2]"
    assert report.restored == [] and report.missing == ["[PAN_1]"]
    assert report.unknown == ["[PAN_1]", "[UPI_2]"]


def test_report_holds_no_values(store):
    report = restore_with_report("[PAN_1] [UPI_9]", "s", store)
    fields = repr((report.restored, report.missing, report.unknown))
    for raw in (PAN, UPI, ACC):
        assert raw not in fields


def test_logs_hold_no_raw_values(store, caplog):
    with caplog.at_level(logging.DEBUG, logger="desiredact"):
        restore("[PAN_1] [UPI_1] [BANK_ACCOUNT_1]", "s", store)
    assert caplog.records
    for raw in (PAN, UPI, ACC):
        assert raw not in caplog.text


# --- round trip with redact --------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request",
        "Hi, I am Ritvik Sharma. Mobile +91 98765 43210, a/c no 50100234567890 "
        "(IFSC HDFC0001234), 12 MG Road, Bengaluru 560001.",
        "Smt. Lakshmi Devi, w/o Shri Ramesh Kumar, DL KA01 20150001234",
        "Booked a flight from Delhi to Chennai on 5th Jan for Rs 4,500",  # nothing to redact
    ],
)
def test_round_trip(text):
    s = VaultStore()
    clean, _ = redact(text, "rt", s)
    assert restore(clean, "rt", s) == text


def test_simulated_llm_reply():
    s = VaultStore()
    clean, _ = redact("My PAN is ABCPK1234F and UPI is ritvik@okhdfcbank, draft a refund request", "c", s)
    reply = (
        "Subject: Refund request\n\nDear Sir/Madam,\nPlease refund to my UPI ID **UPI_1**. "
        "For verification, my PAN is [ PAN_1 ].\n\nRegards"
    )
    assert restore(reply, "c", s) == (
        "Subject: Refund request\n\nDear Sir/Madam,\nPlease refund to my UPI ID **ritvik@okhdfcbank**. "
        "For verification, my PAN is ABCPK1234F.\n\nRegards"
    )
