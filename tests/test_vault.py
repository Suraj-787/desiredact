"""Vault: token format, same value -> same token, sessions, no leaking of raw values."""

import pickle
import threading

import pytest

from desiredact.core import REDACT_ENTITIES
from desiredact.core.vault import TOKEN_LABELS, TOKEN_RE, Vault, VaultStore, normalize


@pytest.fixture
def vault():
    return Vault("s1")


def test_every_redacted_entity_has_a_label():
    assert set(REDACT_ENTITIES) | {"LITERAL"} == set(TOKEN_LABELS)
    assert len(set(TOKEN_LABELS.values())) == len(TOKEN_LABELS)  # labels are unique


def test_token_format_and_numbering(vault):
    assert vault.tokenize("IN_PAN", "ABCPK1234F") == "[PAN_1]"
    assert vault.tokenize("UPI_ID", "ritvik@okhdfcbank") == "[UPI_1]"
    assert vault.tokenize("IN_PAN", "XYZPK9876Q") == "[PAN_2]"
    assert vault.tokenize("BANK_ACCOUNT", "50100234567890") == "[BANK_ACCOUNT_1]"
    for token in vault.tokens():
        assert TOKEN_RE.fullmatch(token)


def test_same_value_same_token(vault):
    t = vault.tokenize("PERSON", "Ritvik Sharma")
    assert vault.tokenize("PERSON", "Ritvik Sharma") == t
    assert len(vault) == 1


@pytest.mark.parametrize(
    "entity, first, second",
    [
        ("IN_PHONE", "+91 98765 43210", "9876543210"),
        ("IN_PHONE", "098765-43210", "+919876543210"),
        ("IN_PAN", "ABCPK1234F", "abcpk1234f"),
        ("IN_AADHAAR", "2345 6789 0124", "234567890124"),
        ("UPI_ID", "Ritvik@OKHDFCBANK", "ritvik@okhdfcbank"),
        ("PERSON", "Ritvik  Sharma", "ritvik sharma"),
        ("PERSON", "K. Ramesh", "K Ramesh"),
        ("IN_DL", "KA01 20150001234", "KA-01-2015-0001234"),
    ],
)
def test_reformatted_value_same_token(vault, entity, first, second):
    assert vault.tokenize(entity, first) == vault.tokenize(entity, second)
    assert vault.value(vault.tokenize(entity, second)) == first  # first surface form kept


def test_different_values_different_tokens(vault):
    assert vault.tokenize("IN_PHONE", "9876543210") != vault.tokenize("IN_PHONE", "9876543211")


def test_same_digits_different_types_are_separate(vault):
    assert vault.tokenize("IN_PHONE", "9876543210") == "[PHONE_1]"
    assert vault.tokenize("BANK_ACCOUNT", "9876543210") == "[BANK_ACCOUNT_1]"


def test_lookup(vault):
    t = vault.tokenize("IFSC", "HDFC0001234")
    assert vault.value(t) == "HDFC0001234"
    assert vault.value("[IFSC_9]") is None
    assert t in vault and "[IFSC_9]" not in vault


def test_normalize_phone_prefixes():
    assert normalize("IN_PHONE", "+91-98765-43210") == normalize("IN_PHONE", "0 98765 43210")


def test_repr_and_pickle_do_not_leak(vault):
    vault.tokenize("IN_PAN", "ABCPK1234F")
    assert "ABCPK1234F" not in repr(vault)
    with pytest.raises(TypeError):
        pickle.dumps(vault)


def test_thread_safe_numbering():
    v = Vault("t")
    values = [f"98765432{i:02d}" for i in range(50)]

    def work():
        for value in values:
            v.tokenize("IN_PHONE", value)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(v.tokens()) == sorted(f"[PHONE_{i}]" for i in range(1, 51))


# --- store ---------------------------------------------------------------------------

class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_sessions_are_isolated():
    store = VaultStore()
    a, b = store.get("a"), store.get("b")
    assert a.tokenize("IN_PAN", "ABCPK1234F") == "[PAN_1]"
    assert b.tokenize("IN_PAN", "XYZPK9876Q") == "[PAN_1]"
    assert a.value("[PAN_1]") == "ABCPK1234F" and b.value("[PAN_1]") == "XYZPK9876Q"
    assert store.get("a") is a


def test_peek_does_not_create():
    store = VaultStore()
    assert store.peek("nope") is None
    assert len(store) == 0


def test_idle_sessions_expire():
    clock = FakeClock()
    store = VaultStore(ttl_seconds=60, clock=clock)
    store.get("old").tokenize("IN_PAN", "ABCPK1234F")
    clock.now = 30
    store.get("fresh")
    clock.now = 80  # "old" idle for 80s, "fresh" for 50s
    assert store.peek("old") is None
    assert store.peek("fresh") is not None


def test_use_refreshes_expiry():
    clock = FakeClock()
    store = VaultStore(ttl_seconds=60, clock=clock)
    store.get("s")
    clock.now = 50
    store.peek("s")
    clock.now = 100
    assert store.peek("s") is not None


def test_lru_cap():
    store = VaultStore(max_sessions=2)
    store.get("a"), store.get("b")
    store.get("a")  # a is now most recent
    store.get("c")
    assert store.peek("b") is None
    assert store.peek("a") is not None and store.peek("c") is not None


def test_drop_clears_values():
    store = VaultStore()
    v = store.get("s")
    v.tokenize("IN_PAN", "ABCPK1234F")
    assert store.drop("s") is True
    assert len(v) == 0 and store.peek("s") is None
    assert store.drop("s") is False


@pytest.mark.parametrize("bad", ["", "   ", None, "x" * 257])
def test_invalid_session_id(bad):
    with pytest.raises(ValueError):
        VaultStore().get(bad)
