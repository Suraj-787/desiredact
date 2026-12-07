"""Server settings, read from the environment and an optional ``.env`` file.

Variables (see ``.env.example``):

* ``GROQ_API_KEY``   key for the upstream LLM; only ``/v1/chat/completions`` needs it.
* ``GROQ_MODEL``     model sent upstream; overrides whatever ``model`` the client asks for.
* ``GROQ_BASE_URL``  OpenAI-compatible base URL (default: Groq).
* ``DESIREDACT_UPSTREAM_TIMEOUT``  seconds to wait for the upstream LLM (default 60).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

DEFAULT_MODEL = "llama-3.3-70b-versatile"
DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"


@dataclass(frozen=True)
class Settings:
    groq_api_key: Optional[str] = None
    groq_model: str = DEFAULT_MODEL
    groq_base_url: str = DEFAULT_BASE_URL
    upstream_timeout: float = 60.0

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
        )

    def __repr__(self) -> str:  # never show the key
        key = "set" if self.groq_api_key else "missing"
        return f"Settings(groq_api_key={key}, groq_model={self.groq_model!r}, groq_base_url={self.groq_base_url!r})"
