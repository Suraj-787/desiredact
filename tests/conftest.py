"""Shared fixtures. All values in tests are synthetic."""

from __future__ import annotations

from typing import List, Tuple

import pytest

from desiredact.core import build_analyzer


@pytest.fixture(scope="session")
def analyzer():
    """Full DesiRedact analyzer (loads en_core_web_lg once per test session)."""
    return build_analyzer()


@pytest.fixture(scope="session")
def found(analyzer):
    """found(text, entity) -> list of matched substrings of that entity type (engine-level)."""

    def _found(text: str, entity: str) -> List[str]:
        results = analyzer.analyze(text=text, language="en")
        return [text[r.start : r.end] for r in results if r.entity_type == entity]

    return _found


def spans(recognizer, text: str, entity: str) -> List[Tuple[str, float]]:
    """Run a recognizer on its own (no NLP artifacts, no context boost)."""
    return [
        (text[r.start : r.end], r.score)
        for r in recognizer.analyze(text, [entity], nlp_artifacts=None)
    ]
