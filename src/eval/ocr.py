"""Deterministic OCR-like noise for grading robustness checks.

The transform mimics common reconstruction errors: missing Vietnamese
diacritics, dropped letters, glued words and a few i/l confusions.
Labels of exam.md stay clean; only the student answer is noised.
"""

from __future__ import annotations

import hashlib
import random
import re
import unicodedata


def strip_diacritics(text: str) -> str:
    text = (text or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def ocr_noise(text: str, seed: str = "ocr") -> str:
    """Return a noised copy of `text`. Same (text, seed) always yields the same result."""
    rng = random.Random(int(hashlib.sha256(f"{seed}\n{text}".encode("utf-8")).hexdigest()[:16], 16))
    chars = list(strip_diacritics(text))
    out: list[str] = []
    i = 0
    while i < len(chars):
        ch = chars[i]
        if ch == " " and rng.random() < 0.08:
            i += 1
            continue
        if ch.isalpha() and rng.random() < 0.025:
            i += 1
            continue
        if ch in "ilIL" and rng.random() < 0.05:
            swap = {"i": "l", "l": "i", "I": "l", "L": "i"}
            out.append(swap[ch])
            i += 1
            continue
        out.append(ch)
        i += 1
    noisy = re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()
    return noisy or strip_diacritics(text)
