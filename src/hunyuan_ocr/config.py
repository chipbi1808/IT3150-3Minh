"""Explicit .env configuration; never mutate process environment or expose tokens."""

import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values


@dataclass(frozen=True)
class APIConfig:
    url: str
    token: str = field(repr=False)
    timeout: float = 180
    file_field: str = "image"

    def __post_init__(self):
        parts = urlsplit(self.url)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
            or any(c.isspace() or ord(c) < 32 for c in self.url)
        ):
            raise ValueError(
                "HUNYUAN_OCR_API_URL requires an HTTP(S) endpoint without credentials/query/fragment"
            )
        try:
            _ = parts.port
        except ValueError:
            raise ValueError("HUNYUAN_OCR_API_URL has an invalid port") from None
        if (
            not isinstance(self.token, str)
            or not self.token.strip()
            or any(ord(c) < 32 or ord(c) > 126 for c in self.token)
        ):
            raise ValueError(
                "HUNYUAN_OCR_API_TOKEN requires a nonempty HTTP header value"
            )
        if (
            type(self.timeout) not in (int, float)
            or not math.isfinite(self.timeout)
            or self.timeout <= 0
        ):
            raise ValueError("HUNYUAN_OCR_API_TIMEOUT must be finite and positive")
        if not isinstance(self.file_field, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_-]*", self.file_field
        ):
            raise ValueError("HUNYUAN_OCR_FILE_FIELD must be a multipart field name")

    @classmethod
    def from_env(cls, path: Path = Path(".env")) -> "APIConfig":
        values = {**dotenv_values(path, interpolate=False), **os.environ}
        keys = (
            "HUNYUAN_OCR_API_URL",
            "HUNYUAN_OCR_API_TOKEN",
            "HUNYUAN_OCR_API_TIMEOUT",
        )
        if any(not values.get(k) for k in keys):
            raise ValueError(
                "Remote mode requires HUNYUAN_OCR_API_URL, HUNYUAN_OCR_API_TOKEN and HUNYUAN_OCR_API_TIMEOUT"
            )
        try:
            timeout = float(values[keys[2]])
        except (ValueError, TypeError):
            raise ValueError(
                "HUNYUAN_OCR_API_TIMEOUT must be numeric seconds"
            ) from None
        return cls(
            values[keys[0]],
            values[keys[1]],
            timeout,
            values.get("HUNYUAN_OCR_FILE_FIELD", "image"),
        )
