"""Custom DesiRedact recognizers (one module per entity type)."""

from .ifsc import IfscRecognizer
from .upi import UpiIdRecognizer

__all__ = ["IfscRecognizer", "UpiIdRecognizer"]
