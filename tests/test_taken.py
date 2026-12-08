"""Token numbers a client has already used ("taken") are never issued again.

Clients (the browser extension) outlive the server's in-memory vault: after a server restart or
idle expiry the page still shows replies with the old tokens. A new value must then get a new
number, so an old [PAN_1] stays a token instead of being restored with the wrong value.
All values synthetic.
"""

import pytest
from fastapi.testclient import TestClient

from desiredact.core.redact import redact
from desiredact.core.restore import restore_with_report
from desiredact.core.vault import MAX_TAKEN, Vault, VaultStore, check_taken
from desiredact.server.app import create_app
from desiredact.server.config import Settings

PAN_A = "ABCPK1234F"
PAN_B = "XYZPK9876Q"


def test_reserve_starts_numbering_above_taken():
    v = Vault("s")
    v.reserve({"PAN": 3, "UPI": 1})
    assert v.tokenize("IN_PAN", PAN_A) == "[PAN_4]"
    assert v.tokenize("UPI_ID", "ritvik@okhdfcbank") == "[UPI_2]"
    assert v.tokenize("IFSC", "HDFC0001234") == "[IFSC_1]"  # labels not listed start at 1


def test_reserve_never_lowers_or_changes_existing_tokens():
    v = Vault("s")
    assert v.tokenize("IN_PAN", PAN_A) == "[PAN_1]"
    assert v.tokenize("IN_PAN", PAN_B) == "[PAN_2]"
    v.reserve({"PAN": 1})  # lower than what this vault issued: no effect
    assert v.tokenize("IN_PAN", PAN_A) == "[PAN_1]"  # same value keeps its token
    assert v.tokenize("IN_PAN", "LMNPK5555Z") == "[PAN_3]"
    assert v.value("[PAN_1]") == PAN_A


@pytest.mark.parametrize(
    "bad",
    [{"FOO": 1}, {"IN_PAN": 1}, {"pan": 1}, {"PAN": -1}, {"PAN": MAX_TAKEN + 1}, {"PAN": 1.5}, {"PAN": True}, {"PAN": "1"}],
)
def test_check_taken_rejects(bad):
    with pytest.raises(ValueError):
        check_taken(bad)


def test_check_taken_accepts_known_labels_and_bounds():
    ok = {"PAN": 0, "BANK_ACCOUNT": MAX_TAKEN, "LITERAL": 2, "VOTER_ID": 1}
    assert check_taken(ok) == ok


def test_server_restart_new_value_gets_new_number_and_old_token_stays(analyzer):
    """The extension's scenario: same conversation, server restarted in between."""
    before = VaultStore()
    clean, _ = redact(f"My PAN is {PAN_A}", "conv", before)
    assert clean == "My PAN is [PAN_1]"
    old_reply = "Your PAN [PAN_1] is noted."
    assert restore_with_report(old_reply, "conv", before).text == f"Your PAN {PAN_A} is noted."

    after = VaultStore()  # the restart: every value is gone, the client remembers PAN -> 1
    clean, _ = redact(f"Use PAN {PAN_B} instead", "conv", after, taken={"PAN": 1})
    assert clean == "Use PAN [PAN_2] instead"
    report = restore_with_report(old_reply + " New: [PAN_2].", "conv", after)
    assert report.text == f"Your PAN [PAN_1] is noted. New: {PAN_B}."  # never the wrong value
    assert report.unknown == ["[PAN_1]"]


@pytest.fixture
def client(analyzer):
    app = create_app(Settings(groq_api_key=None), store=VaultStore())
    with TestClient(app) as client:
        yield client


def test_redact_endpoint_uses_taken(client):
    r = client.post("/redact", json={"session_id": "s1", "text": f"My PAN is {PAN_A}", "taken": {"PAN": 7}})
    assert r.status_code == 200
    assert r.json()["text"] == "My PAN is [PAN_8]"
    assert r.json()["tokens"] == ["[PAN_8]"]


@pytest.mark.parametrize(
    "taken",
    [{"FOO": 1}, {"PAN": -1}, {"PAN": MAX_TAKEN + 1}, {"PAN": "1"}, {"PAN": 1.5}, {"PAN": True}, ["PAN"], "PAN"],
)
def test_redact_endpoint_rejects_bad_taken(client, taken):
    r = client.post("/redact", json={"session_id": "s1", "text": f"My PAN is {PAN_A}", "taken": taken})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_request"
    assert PAN_A not in r.text


def test_redact_endpoint_rejects_too_many_taken_entries(client):
    taken = {f"X{i}": 1 for i in range(40)}
    r = client.post("/redact", json={"session_id": "s1", "text": "hi", "taken": taken})
    assert r.status_code == 422


def test_redact_endpoint_without_taken_unchanged(client):
    r = client.post("/redact", json={"session_id": "s2", "text": f"My PAN is {PAN_A}"})
    assert r.json()["text"] == "My PAN is [PAN_1]"
