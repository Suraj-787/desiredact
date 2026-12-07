"""Shared fixtures. All values in tests are synthetic."""

from __future__ import annotations

from typing import List, Tuple

import pytest

from desiredact.core import analyze, build_analyzer

from .server_fakes import stop_started_clients


@pytest.fixture(scope="session")
def analyzer():
    """Full DesiRedact analyzer (loads en_core_web_lg once per test session)."""
    return build_analyzer()


@pytest.fixture(scope="session")
def found(analyzer):
    """found(text, entity) -> substrings of that entity type after the full pipeline
    (allow-list + context + overlap resolution)."""

    def _found(text: str, entity: str) -> List[str]:
        return [text[r.start : r.end] for r in analyze(text) if r.entity_type == entity]

    return _found


@pytest.fixture(scope="session")
def detect(analyzer):
    """detect(text) -> [(entity_type, substring)] after the full pipeline."""

    def _detect(text: str) -> List[Tuple[str, str]]:
        return [(r.entity_type, text[r.start : r.end]) for r in analyze(text)]

    return _detect


def spans(recognizer, text: str, entity: str) -> List[Tuple[str, float]]:
    """Run a recognizer on its own (no NLP artifacts, no context boost)."""
    return [
        (text[r.start : r.end], r.score)
        for r in recognizer.analyze(text, [entity], nlp_artifacts=None)
    ]


@pytest.fixture(autouse=True)
def _stop_started_clients():
    """Run the shutdown of every app started with server_fakes.started_client in this test."""
    yield
    stop_started_clients()
