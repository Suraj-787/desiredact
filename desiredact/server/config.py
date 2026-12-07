"""Server settings, read from the environment and an optional ``.env`` file.

Variables (see ``.env.example``):

* ``GROQ_API_KEY``   key for the upstream LLM; only ``/v1/chat/completions`` needs it.
* ``GROQ_MODEL``     model sent upstream; overrides whatever ``model`` the client asks for.
* ``GROQ_BASE_URL``  OpenAI-compatible base URL (default: Groq).
* ``DESIREDACT_UPSTREAM_TIMEOUT``  seconds to wait for the upstream LLM (default 60).
* ``REASONING_MODE`` what to do with the ``reasoning`` text reasoning models (Groq's gpt-oss)
  return next to ``content``: ``drop`` (default: removed, and not requested where the model
  allows that), ``restore`` (real values put back, like content) or ``keep`` (passed on as
  received, tokens and all).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

DEFAULT_MODEL = "llama-3.3-70b-versatile"
DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
REASONING_MODES = ("drop", "restore", "keep")


@dataclass(frozen=True)
class Settings:
    groq_api_key: Optional[str] = None
    groq_model: str = DEFAULT_MODEL
    groq_base_url: str = DEFAULT_BASE_URL
    upstream_timeout: float = 60.0
    reasoning_mode: str = "drop"

    def __post_init__(self) -> None:
        if self.reasoning_mode not in REASONING_MODES:
            raise ValueError(
                f"REASONING_MODE must be one of {', '.join(REASONING_MODES)}, not {self.reasoning_mode!r}"
            )

    @classmethod
    def from_env(cls, dotenv: bool = True) -> "Settings":
        """Settings from ``os.environ``; with ``dotenv`` a ``.env`` found from the working
        directory upwards fills in variables that are not already set."""
        if dotenv:
            from dotenv import find_dotenv, load_dotenv

            load_dotenv(find_dotenv(usecwd=True), override=False)
        key = os.environ.get("GROQ_API_KEY", "").strip()
        return cls(
            groq_api_key=key or None,
            groq_model=os.environ.get("GROQ_MODEL", "").strip() or DEFAULT_MODEL,
            groq_base_url=(os.environ.get("GROQ_BASE_URL", "").strip() or DEFAULT_BASE_URL).rstrip("/"),
            upstream_timeout=float(os.environ.get("DESIREDACT_UPSTREAM_TIMEOUT", "") or 60.0),
            reasoning_mode=os.environ.get("REASONING_MODE", "").strip().lower() or "drop",
        )

    def __repr__(self) -> str:  # never show the key
        key = "set" if self.groq_api_key else "missing"
        return (
            f"Settings(groq_api_key={key}, groq_model={self.groq_model!r}, "
            f"groq_base_url={self.groq_base_url!r}, reasoning_mode={self.reasoning_mode!r})"
        )
