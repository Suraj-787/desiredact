"""Print made-up but format-valid Indian IDs to paste into hand-written test messages.

    python -m eval.fake_ids              # 3 of each, fresh values every run
    python -m eval.fake_ids -n 5 --seed 7

Formats and check digits are the published ones used by eval/generate_dataset.py (see its
docstring). Aadhaar numbers carry a correct Verhoeff check digit and GSTINs a correct mod-36
check character; a separate group of Aadhaar-shaped numbers with a wrong check digit is printed
for hard negatives. Every value is random: none belongs to a real person, but do not reuse one
across the synthetic and hand-written sets.
"""

from __future__ import annotations

import argparse
import random
import sys

from eval.generate_dataset import (
    BANK_CODES,
    DIGITS,
    GST_STATES,
    STATE_CODES,
    UPPER,
    gstin_check_char,
    verhoeff_check_digit,
)

SERIES_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # no I / O on number plates
PASSPORT_LETTERS = "ABCDEFGHJKLMNPRSTUVWYZ"
PAN_HOLDER_TYPES = "PPPPPPCHFT"  # mostly individuals (P); company, HUF, firm, trust


class Fake:
    def __init__(self, seed: int | None = None):
        self.r = random.Random(seed)

    def _digits(self, n: int, first: str = DIGITS) -> str:
        return self.r.choice(first) + "".join(self.r.choice(DIGITS) for _ in range(n - 1))

    def _letters(self, n: int, alphabet: str = UPPER) -> str:
        return "".join(self.r.choice(alphabet) for _ in range(n))

    def _rto(self) -> str:
        return f"{self.r.randint(1, 70):02d}"

    def aadhaar(self) -> str:
        body = self._digits(11, first="23456789")
        d = body + verhoeff_check_digit(body)
        return f"{d[:4]} {d[4:8]} {d[8:]}"

    def aadhaar_bad_check(self) -> str:
        body = self._digits(11, first="23456789")
        good = verhoeff_check_digit(body)
        d = body + self.r.choice([x for x in DIGITS if x != good])
        return f"{d[:4]} {d[4:8]} {d[8:]}"

    def pan(self, holder: str | None = None) -> str:
        holder = holder or self.r.choice(PAN_HOLDER_TYPES)
        return self._letters(3) + holder + self._letters(1) + self._digits(4) + self._letters(1)

    def gstin(self) -> str:
        first14 = self.r.choice(GST_STATES) + self.pan(self.r.choice("CFPH")) + self.r.choice("123456789") + "Z"
        return first14 + gstin_check_char(first14)

    def ifsc(self) -> str:
        branch = self._digits(6) if self.r.random() < 0.8 else self._letters(2) + self._digits(4)
        return self.r.choice(BANK_CODES) + "0" + branch

    def voter(self) -> str:
        return self._letters(3) + self._digits(7)

    def voter_old(self) -> str:
        st = self.r.choice(["KA", "AP", "MH", "TN", "GJ"])
        return f"{st}/{self._digits(2)}/{self._digits(3)}/{self._digits(6)}"

    def passport(self) -> str:
        return self.r.choice(PASSPORT_LETTERS) + self._digits(7, first="123456789")

    def dl(self) -> str:
        st, rto = self.r.choice(STATE_CODES), self._rto()
        year, serial = str(self.r.randint(1995, 2024)), f"{self.r.randint(1, 9999999):07d}"
        return self.r.choice([f"{st}{rto}{year}{serial}", f"{st}{rto} {year}{serial}", f"{st}-{rto}{year}{serial}"])

    def _plate_parts(self, series_len: int) -> tuple[str, str, str, str]:
        return (self.r.choice(STATE_CODES), self._rto(), self._letters(series_len, SERIES_LETTERS),
                f"{self.r.randint(1, 9999):04d}")

    def vehicle_spaced(self) -> str:
        return " ".join(self._plate_parts(2))

    def vehicle_compact(self) -> str:
        return "".join(self._plate_parts(2))

    def vehicle_dashed(self) -> str:
        return "-".join(self._plate_parts(2))

    def vehicle_single_series(self) -> str:
        return " ".join(self._plate_parts(1))

    def vehicle_bh(self) -> str:
        yy = self.r.choice(["21", "22", "23", "24", "25"])
        return f"{yy} BH {self._digits(4, first='123456789')} {self._letters(2, SERIES_LETTERS)}"


# (heading, Fake method name). Headings start with the gold label the value should get.
GROUPS = [
    ("IN_AADHAAR (valid Verhoeff check digit)", "aadhaar"),
    ("not PII: Aadhaar-shaped, WRONG check digit (hard negatives)", "aadhaar_bad_check"),
    ("IN_PAN", "pan"),
    ("IN_GSTIN (valid check character)", "gstin"),
    ("IFSC", "ifsc"),
    ("IN_VOTER (EPIC)", "voter"),
    ("IN_VOTER (older state format)", "voter_old"),
    ("IN_PASSPORT", "passport"),
    ("IN_DL", "dl"),
    ("IN_VEHICLE_REGISTRATION (spaced)", "vehicle_spaced"),
    ("IN_VEHICLE_REGISTRATION (compact)", "vehicle_compact"),
    ("IN_VEHICLE_REGISTRATION (dashed)", "vehicle_dashed"),
    ("IN_VEHICLE_REGISTRATION (one-letter series)", "vehicle_single_series"),
    ("IN_VEHICLE_REGISTRATION (Bharat series)", "vehicle_bh"),
]


def generate(n: int = 3, seed: int | None = None) -> list[tuple[str, list[str]]]:
    f = Fake(seed)
    return [(heading, [getattr(f, method)() for _ in range(n)]) for heading, method in GROUPS]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-n", type=int, default=3, help="values per type (default 3)")
    ap.add_argument("--seed", type=int, default=None, help="fix the output (default: new values each run)")
    args = ap.parse_args(argv)
    if args.n < 1:
        ap.error("-n must be at least 1")
    for heading, values in generate(args.n, args.seed):
        print(heading)
        for v in values:
            print(f"  {v}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
