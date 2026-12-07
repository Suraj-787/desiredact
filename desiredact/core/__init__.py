"""Core detection engine."""

from .engine import (
    CUSTOM_ENTITIES,
    INDIAN_BUILTIN_ENTITIES,
    analyze,
    build_analyzer,
)

__all__ = ["CUSTOM_ENTITIES", "INDIAN_BUILTIN_ENTITIES", "analyze", "build_analyzer"]
