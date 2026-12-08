"""Word lists shared by the recognizers (loaded once from ``data/*.txt``).

Files hold whitespace-separated lower-case words; ``#`` starts a comment.
"""

from __future__ import annotations

from functools import lru_cache
from importlib import resources
from typing import FrozenSet

_PACKAGE = "desiredact.core.recognizers"


@lru_cache(maxsize=None)
def load(name: str) -> FrozenSet[str]:
    text = resources.files(_PACKAGE).joinpath("data", f"{name}.txt").read_text(encoding="utf-8")
    words = set()
    for line in text.splitlines():
        words.update(line.split("#", 1)[0].lower().split())
    return frozenset(words)


def first_names() -> FrozenSet[str]:
    """All gazetteer first names, including the ambiguous ones."""
    return load("first_names") | load("ambiguous_names")


def ambiguous_names() -> FrozenSet[str]:
    return load("ambiguous_names")


def surnames() -> FrozenSet[str]:
    return load("surnames")


def places() -> FrozenSet[str]:
    return load("places")


def stopwords() -> FrozenSet[str]:
    return load("stopwords")


def chat_words() -> FrozenSet[str]:
    """Hinglish function words, verbs, chat spellings and form vocabulary: never a name."""
    return load("chat_words")


def locality_words() -> FrozenSet[str]:
    return load("locality_words")


def brands() -> FrozenSet[str]:
    return load("brands")


def non_name_words() -> FrozenSet[str]:
    return load("non_name_words")


# Place-name endings common across Indian languages (Jaipur, Hyderabad, Mysuru, Yelahanka is
# not covered and has to be in places.txt). Used only as address context, never for PERSON.
PLACE_SUFFIXES = (
    "nagar", "pur", "puram", "abad", "halli", "palya", "wadi", "gaon", "ganj", "garh",
    "pet", "peth", "pally", "palli", "kere", "uru", "vihar", "kunj", "bagh", "puri",
)


def looks_like_place(token: str) -> bool:
    t = token.lower()
    return t in places() or (len(t) >= 6 and t.endswith(PLACE_SUFFIXES))


def festivals() -> FrozenSet[str]:
    return load("festivals")
