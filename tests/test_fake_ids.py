"""eval/fake_ids.py: every printed value has the published shape and a correct check digit."""

import re

import pytest

from eval.fake_ids import GROUPS, Fake, generate, main
from eval.generate_dataset import BANK_CODES, verhoeff_valid

N = 200
_GST_CH = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_valid(g: str) -> bool:
    """Validate all 15 characters (Luhn mod 36), written independently of the generator:
    from the right, weights 1, 2, 1, 2 ...; sum of quotient + remainder of each product by 36."""
    total = 0
    for i, ch in enumerate(reversed(g)):
        prod = _GST_CH.index(ch) * (2 if i % 2 else 1)
        total += prod // 36 + prod % 36
    return total % 36 == 0


@pytest.fixture(scope="module")
def groups():
    return dict(generate(n=N, seed=12345))


def values(groups, method):
    heading = next(h for h, m in GROUPS if m == method)
    return groups[heading]


def test_gstin_validator_on_hand_computed_value():
    # 29ABCPK1234F1Z + check char, computed by hand: with weights 1, 2, 1, 2 ... from the left,
    # the sum of (q+r) over the 14 chars is 179 -> (36 - 179 % 36) % 36 = 1.
    assert gstin_valid("29ABCPK1234F1Z1")
    assert not gstin_valid("29ABCPK1234F1Z2")


def test_aadhaar_valid_check_digit(groups):
    for v in values(groups, "aadhaar"):
        assert re.fullmatch(r"[2-9]\d{3} \d{4} \d{4}", v), v
        assert verhoeff_valid(v.replace(" ", "")), v


def test_bad_aadhaar_fails_check_digit(groups):
    for v in values(groups, "aadhaar_bad_check"):
        assert re.fullmatch(r"[2-9]\d{3} \d{4} \d{4}", v), v
        assert not verhoeff_valid(v.replace(" ", "")), v


def test_pan_shape(groups):
    for v in values(groups, "pan"):
        assert re.fullmatch(r"[A-Z]{3}[PCHFT][A-Z]\d{4}[A-Z]", v), v


def test_gstin_shape_and_check_char(groups):
    for v in values(groups, "gstin"):
        assert re.fullmatch(r"\d{2}[A-Z]{3}[CFPH][A-Z]\d{4}[A-Z][1-9]Z[0-9A-Z]", v), v
        assert gstin_valid(v), v


def test_ifsc_shape_and_bank_code(groups):
    for v in values(groups, "ifsc"):
        assert re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", v), v
        assert v[:4] in BANK_CODES


def test_voter_shapes(groups):
    for v in values(groups, "voter"):
        assert re.fullmatch(r"[A-Z]{3}\d{7}", v), v
    for v in values(groups, "voter_old"):
        assert re.fullmatch(r"[A-Z]{2}/\d{2}/\d{3}/\d{6}", v), v


def test_passport_shape(groups):
    for v in values(groups, "passport"):
        assert re.fullmatch(r"[A-PR-WYZ][1-9]\d{6}", v) and v[0] not in "IOQX", v


def test_dl_shape(groups):
    for v in values(groups, "dl"):
        m = re.fullmatch(r"([A-Z]{2})-?(\d{2}) ?(\d{4})(\d{7})", v)
        assert m, v
        assert 1 <= int(m.group(2)) <= 70 and 1995 <= int(m.group(3)) <= 2024


@pytest.mark.parametrize(
    "method, pattern",
    [
        ("vehicle_spaced", r"[A-Z]{2} \d{2} [A-HJ-NP-Z]{2} \d{4}"),
        ("vehicle_compact", r"[A-Z]{2}\d{2}[A-HJ-NP-Z]{2}\d{4}"),
        ("vehicle_dashed", r"[A-Z]{2}-\d{2}-[A-HJ-NP-Z]{2}-\d{4}"),
        ("vehicle_single_series", r"[A-Z]{2} \d{2} [A-HJ-NP-Z] \d{4}"),
        ("vehicle_bh", r"2[1-5] BH [1-9]\d{3} [A-HJ-NP-Z]{2}"),
    ],
)
def test_vehicle_formats(groups, method, pattern):
    for v in values(groups, method):
        assert re.fullmatch(pattern, v), v
        assert not v.endswith("0000"), v  # plate numbers run 0001-9999


def test_seed_is_reproducible_and_default_is_fresh():
    assert generate(3, seed=1) == generate(3, seed=1)
    assert generate(3, seed=1) != generate(3, seed=2)
    assert Fake().aadhaar() != Fake().aadhaar()  # unseeded: 1 in 10^11 chance of a clash


def test_cli_prints_every_group(capsys):
    assert main(["-n", "2", "--seed", "3"]) == 0
    out = capsys.readouterr().out
    for heading, _ in GROUPS:
        assert heading in out
    assert len([ln for ln in out.splitlines() if ln.startswith("  ")]) == 2 * len(GROUPS)
