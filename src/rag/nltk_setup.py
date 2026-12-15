"""Point NLTK (used by LlamaIndex's SentenceSplitter) at a cache under $HOME.

NLTK refuses caches whose path has a group/world-writable ancestor. The HUST
workspace uses umask 002, so the default cache inside .venv is rejected.
Must run before LlamaIndex first touches NLTK.
"""

from __future__ import annotations

import os
from pathlib import Path

NLTK_DIR = Path(os.getenv("NLTK_DATA", str(Path.home() / "nltk_data"))).expanduser()
_PACKAGES = (("stopwords", "corpora"), ("punkt_tab", "tokenizers"))


def ensure_nltk_data() -> None:
    os.environ["NLTK_DATA"] = str(NLTK_DIR)
    import nltk

    if str(NLTK_DIR) not in nltk.data.path:
        nltk.data.path.insert(0, str(NLTK_DIR))
    for package, kind in _PACKAGES:
        try:
            nltk.data.find(f"{kind}/{package}", paths=[str(NLTK_DIR)])
        except LookupError:
            NLTK_DIR.mkdir(parents=True, exist_ok=True)
            NLTK_DIR.chmod(0o700)
            nltk.download(package, download_dir=str(NLTK_DIR), quiet=True)
            for path in [NLTK_DIR / kind, *(NLTK_DIR / kind).rglob("*")]:
                path.chmod(0o700 if path.is_dir() else 0o600)
