"""Per-session, in-memory map between real values and tokens.

* Tokens look like ``[TYPE_N]``: ``TYPE`` is a short label per entity (``IN_PAN`` -> ``PAN``) and
  ``N`` counts per label within the session, starting at 1.
* The same value always gets the same token within a session, also when it is written
  differently: ``+91 98765 43210`` and ``9876543210`` are one phone number, ``abcpk1234f`` and
  ``ABCPK1234F`` one PAN. Restoration returns the form the user typed first.
* Nothing is written to disk: vaults refuse to be pickled, and their ``repr`` shows counts only.
  Sessions expire after ``ttl_seconds`` without use, and the store keeps at most
  ``max_sessions`` (least recently used are dropped first).
"""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from typing import Callable, Dict, List, Optional, Tuple

# Entity type -> token label. Labels are what the LLM sees, so they are short and readable.
TOKEN_LABELS: Dict[str, str] = {
    "UPI_ID": "UPI",
    "IFSC": "IFSC",
    "IN_PHONE": "PHONE",
    "BANK_ACCOUNT": "BANK_ACCOUNT",
    "IN_DL": "DL",
    "PIN_CODE": "PINCODE",
    "IN_AADHAAR": "AADHAAR",
    "IN_PAN": "PAN",
    "IN_VEHICLE_REGISTRATION": "VEHICLE",
    "IN_VOTER": "VOTER_ID",
    "IN_PASSPORT": "PASSPORT",
    "IN_GSTIN": "GSTIN",
    "EMAIL_ADDRESS": "EMAIL",
    "PERSON": "PERSON",
    "CREDIT_CARD": "CARD",
    "IP_ADDRESS": "IP",
    "LITERAL": "LITERAL",
}

# Pseudo-entity for token-shaped text the user typed themselves ("[PAN_1]"). redact() stores it
# under its own token so restore() gives back the user's literal text, never a real value.
LITERAL = "LITERAL"

TOKEN_RE = re.compile(r"\[([A-Z][A-Z_]*?)_(\d+)\]")


def label_for(entity_type: str) -> str:
    return TOKEN_LABELS.get(entity_type, entity_type.upper())


# Highest token number a client may declare as already taken (see Vault.reserve). Tokens stay
# within the 1-6 digit numbers restore() matches.
MAX_TAKEN = 99_999


def check_taken(taken: Dict[str, int]) -> Dict[str, int]:
    """Validate a client's "already taken" map {label: highest number used}: known token labels
    only (``PAN``, ``UPI``, ``BANK_ACCOUNT`` ...), integers 0..MAX_TAKEN. Returns it unchanged."""
    known = set(TOKEN_LABELS.values())
    for label, n in taken.items():
        if label not in known:
            raise ValueError(f"unknown token label {label!r}")
        if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= MAX_TAKEN:
            raise ValueError(f"taken[{label!r}] must be an integer from 0 to {MAX_TAKEN}")
    return taken


def format_token(label: str, n: int) -> str:
    return f"[{label}_{n}]"


def _digits(v: str) -> str:
    return re.sub(r"\D", "", v)


def _alnum_upper(v: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", v).upper()


def _phone(v: str) -> str:
    d = _digits(v)
    return d[-10:] if len(d) > 10 else d  # drop +91 / 0091 / 0 prefixes


def _person(v: str) -> str:
    return " ".join(v.replace(".", " ").split()).casefold()


_NORMALIZERS: Dict[str, Callable[[str], str]] = {
    "IN_PHONE": _phone,
    "IN_AADHAAR": _digits,
    "BANK_ACCOUNT": _digits,
    "CREDIT_CARD": _digits,
    "PIN_CODE": _digits,
    "IN_PAN": _alnum_upper,
    "IFSC": _alnum_upper,
    "IN_GSTIN": _alnum_upper,
    "IN_DL": _alnum_upper,
    "IN_VOTER": _alnum_upper,
    "IN_PASSPORT": _alnum_upper,
    "IN_VEHICLE_REGISTRATION": _alnum_upper,
    "UPI_ID": str.lower,
    "EMAIL_ADDRESS": str.lower,
    "PERSON": _person,
}


def normalize(entity_type: str, value: str) -> str:
    """Key under which two surface forms count as the same value."""
    return _NORMALIZERS.get(entity_type, str.strip)(value.strip())


class Vault:
    """Real value <-> token map for one session. Thread-safe."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self._lock = threading.Lock()
        self._token_by_key: Dict[Tuple[str, str], str] = {}
        self._value_by_token: Dict[str, str] = {}
        self._entity_by_token: Dict[str, str] = {}
        self._counters: Dict[str, int] = {}

    def tokenize(self, entity_type: str, value: str) -> str:
        """Token for ``value``; creates one the first time the value is seen."""
        label = label_for(entity_type)
        key = (label, normalize(entity_type, value))
        with self._lock:
            token = self._token_by_key.get(key)
            if token is None:
                n = self._counters.get(label, 0) + 1
                self._counters[label] = n
                token = format_token(label, n)
                self._token_by_key[key] = token
                self._value_by_token[token] = value
                self._entity_by_token[token] = entity_type
            return token

    def reserve(self, taken: Dict[str, int]) -> None:
        """Never issue a number at or below ``taken[label]`` for that label.

        Clients that outlive this vault (a server restart, idle expiry) still show replies with
        the old tokens. Without this, a new value would get [PAN_1] again and those old replies
        would be restored with the wrong value. Numbers only ever go up; values are untouched.
        """
        check_taken(taken)
        with self._lock:
            for label, n in taken.items():
                if n > self._counters.get(label, 0):
                    self._counters[label] = n

    def value(self, token: str) -> Optional[str]:
        """Real value for a canonical token (``[PAN_1]``), or None."""
        with self._lock:
            return self._value_by_token.get(token)

    def tokens(self) -> List[str]:
        with self._lock:
            return list(self._value_by_token)

    def entries(self) -> List[Tuple[str, str, str]]:
        """(token, entity_type, value) for every stored value. Internal: holds raw values."""
        with self._lock:
            return [(t, self._entity_by_token[t], v) for t, v in self._value_by_token.items()]

    def labels(self) -> List[str]:
        with self._lock:
            return list(self._counters)

    def clear(self) -> None:
        with self._lock:
            self._token_by_key.clear()
            self._value_by_token.clear()
            self._entity_by_token.clear()
            self._counters.clear()

    def __len__(self) -> int:
        return len(self._value_by_token)

    def __contains__(self, token: object) -> bool:
        return token in self._value_by_token

    def __repr__(self) -> str:  # never show values
        return f"Vault(session={self.session_id!r}, tokens={len(self)})"

    def __reduce__(self):
        raise TypeError("Vault holds raw PII and must not be pickled or persisted")


class VaultStore:
    """Session id -> Vault, in memory, with idle expiry and an LRU cap."""

    def __init__(
        self,
        ttl_seconds: float = 3600.0,
        max_sessions: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_sessions = max_sessions
        self._clock = clock
        self._lock = threading.Lock()
        self._vaults: "OrderedDict[str, Tuple[Vault, float]]" = OrderedDict()

    @staticmethod
    def _check(session_id: str) -> None:
        if not isinstance(session_id, str) or not session_id.strip() or len(session_id) > 256:
            raise ValueError("session_id must be a non-empty string of at most 256 characters")

    def _purge(self, now: float) -> None:
        while self._vaults:
            sid, (_, last) = next(iter(self._vaults.items()))
            if now - last <= self.ttl_seconds:
                break
            del self._vaults[sid]

    def get(self, session_id: str) -> Vault:
        """Vault for the session, created if missing; marks the session as used."""
        self._check(session_id)
        now = self._clock()
        with self._lock:
            self._purge(now)
            entry = self._vaults.pop(session_id, None)
            vault = entry[0] if entry else Vault(session_id)
            self._vaults[session_id] = (vault, now)
            while len(self._vaults) > self.max_sessions:
                self._vaults.popitem(last=False)
            return vault

    def peek(self, session_id: str) -> Optional[Vault]:
        """Existing vault or None; does not create one. Marks the session as used."""
        self._check(session_id)
        now = self._clock()
        with self._lock:
            self._purge(now)
            entry = self._vaults.pop(session_id, None)
            if entry is None:
                return None
            self._vaults[session_id] = (entry[0], now)
            return entry[0]

    def drop(self, session_id: str) -> bool:
        with self._lock:
            entry = self._vaults.pop(session_id, None)
        if entry:
            entry[0].clear()
        return entry is not None

    def __len__(self) -> int:
        return len(self._vaults)


# Process-wide default store used by redact() / restore() and the server.
default_store = VaultStore()
