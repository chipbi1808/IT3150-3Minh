"""Compatibility API backed by the shared canonical preprocessing contract."""

from src.contracts.io import fingerprint
from src.contracts.preprocessing import validate_config, validate_manifest

__all__ = [
    "InputError",
    "check_dimensions",
    "fingerprint",
    "validate_config",
    "validate_manifest",
]


class InputError(ValueError):
    """A page failure with a machine-readable code and optional observed digest."""

    def __init__(self, code: str, message: str, observed_sha256: str | None = None):
        super().__init__(message)
        self.code = code
        self.observed_sha256 = observed_sha256


def check_dimensions(size: tuple[int, int], config: dict) -> None:
    if (
        min(size) < 1
        or max(size) > config["max_dimension"]
        or size[0] * size[1] > config["max_pixels"]
    ):
        raise InputError(
            "IMAGE_LIMIT_EXCEEDED", "Image dimensions exceed configured limits"
        )
