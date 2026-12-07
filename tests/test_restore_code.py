"""restore() inside Markdown code: fenced blocks, indented blocks, inline code (synthetic values)."""

import pytest

from desiredact.core.restore import restore
from desiredact.core.vault import VaultStore

PAN = "ABCPK1234F"
PHONE = "+91 98765 43210"
UPI = "ritvik@okhdfcbank"


@pytest.fixture
def store():
    s = VaultStore()
    v = s.get("s")
    v.tokenize("IN_PAN", PAN)  # [PAN_1]
    v.tokenize("IN_PHONE", PHONE)  # [PHONE_1]
    v.tokenize("UPI_ID", UPI)  # [UPI_1]
    return s


def test_fenced_block(store):
    reply = (
        "Here is the code:\n\n"
        "```python\n"
        'pan = "[PAN_1]"\n'
        "phone = 'PHONE_1'  # from [PHONE_1]\n"
        "```\n"
    )
    assert restore(reply, "s", store) == (
        "Here is the code:\n\n"
        "```python\n"
        f'pan = "{PAN}"\n'
        f"phone = '{PHONE}'  # from {PHONE}\n"
        "```\n"
    )


def test_tilde_fence_and_json(store):
    reply = '~~~json\n{"pan": "[PAN_1]", "upi": "UPI_1"}\n~~~'
    assert restore(reply, "s", store) == f'~~~json\n{{"pan": "{PAN}", "upi": "{UPI}"}}\n~~~'


def test_indented_code_block(store):
    reply = "Run:\n\n    curl -d upi=[UPI_1] https://example.invalid/pay\n"
    assert restore(reply, "s", store) == f"Run:\n\n    curl -d upi={UPI} https://example.invalid/pay\n"


@pytest.mark.parametrize(
    "inline, expected",
    [
        ("`[PAN_1]`", f"`{PAN}`"),
        ("`PAN_1`", f"`{PAN}`"),
        ("``[PAN_1]``", f"``{PAN}``"),
        ("`pan=PAN_1`", f"`pan={PAN}`"),
        ("`f\"{PAN_1}\"`", f"`f\"{PAN}\"`"),
    ],
)
def test_inline_code(store, inline, expected):
    assert restore(f"Use {inline} in the form.", "s", store) == f"Use {expected} in the form."


@pytest.mark.parametrize(
    "code",
    [
        "phone_1 = get_phone()",  # identifier the LLM made up, lower-case
        "for pan_1 in pans:",
        "self.upi_1 = None",
        "PAN_1x = 3",
        "MY_PAN_1 = 3",
    ],
)
def test_code_identifiers_left_alone(store, code):
    reply = f"```python\n{code}\n```"
    assert restore(reply, "s", store) == reply
