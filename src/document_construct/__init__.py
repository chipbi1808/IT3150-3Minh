"""Offline document assembly from immutable line OCR metadata."""

__version__ = "1.0.0"

from .assembly import construct_document

__all__ = ["construct_document", "__version__"]
