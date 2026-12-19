"""Stable errors suitable for persisted page outcomes."""


class OCRError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
