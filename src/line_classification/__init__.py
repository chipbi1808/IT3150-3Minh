"""Offline, additive line classification of immutable HunyuanOCR artifacts."""

from .rules import classify_content

__version__ = "1.1.0"

__all__ = ["classify_content"]
