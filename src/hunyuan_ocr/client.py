"""Transport only: return body bytes before any JSON/schema validation."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Protocol

import requests
from urllib3.exceptions import ReadTimeoutError

from .config import APIConfig
from .errors import OCRError


@dataclass(frozen=True)
class APIResponse:
    body: bytes
    status_code: int
    elapsed_seconds: float


class OCRClient(Protocol):
    def describe(self) -> dict: ...

    def recognize(self, png: bytes) -> APIResponse: ...


class HunyuanOCRClient:
    def __init__(self, config: APIConfig):
        self.config = config

    def describe(self) -> dict:
        return {
            "mode": "remote",
            "api_url": self.config.url,
            "timeout_seconds": self.config.timeout,
            "file_field": self.config.file_field,
            "method": "POST",
        }

    def recognize(self, png: bytes) -> APIResponse:
        started = monotonic()
        try:
            # Do not follow redirects or retry costly inference implicitly.
            with requests.post(
                self.config.url,
                headers={
                    "Authorization": f"Bearer {self.config.token}",
                    "Accept": "application/json",
                },
                files={self.config.file_field: ("normalized.png", png, "image/png")},
                timeout=self.config.timeout,
                allow_redirects=False,
            ) as response:
                return APIResponse(
                    response.content, response.status_code, monotonic() - started
                )
        except requests.Timeout:
            raise OCRError("API_TIMEOUT", "HunyuanOCR request timed out") from None
        except requests.ConnectionError as error:
            # requests wraps a timeout while consuming the body in ConnectionError.
            if error.args and isinstance(error.args[0], ReadTimeoutError):
                raise OCRError(
                    "API_TIMEOUT", "HunyuanOCR response body timed out"
                ) from None
            raise OCRError(
                "API_CONNECTION_ERROR",
                "HunyuanOCR connection failed or was interrupted",
            ) from None
        except requests.exceptions.ChunkedEncodingError:
            raise OCRError(
                "API_CONNECTION_ERROR", "HunyuanOCR response was interrupted"
            ) from None
        except requests.RequestException:
            raise OCRError(
                "API_TRANSPORT_ERROR", "HunyuanOCR transport failed"
            ) from None


class MockHunyuanOCRClient:
    """Replay fixture bytes through the same validation and artifact path."""

    def __init__(self, fixture: Path):
        self.body = Path(fixture).read_bytes()

    def describe(self) -> dict:
        return {"mode": "mock", "fixture_sha256": sha256(self.body).hexdigest()}

    def recognize(self, png: bytes) -> APIResponse:
        return APIResponse(self.body, 200, 0.0)
