"""Independent, offline mathematical formula recognition."""

__version__ = "1.0.0"
__all__ = ["MFRRecognizer", "__version__"]


def __getattr__(name):
    if name == "MFRRecognizer":
        from .model import MFRRecognizer

        return MFRRecognizer
    raise AttributeError(name)
