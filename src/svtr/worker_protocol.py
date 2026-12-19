"""SVTR protocol exports; bounded JSON codec shared with the OCR supervisor."""
from src.contracts.ipc import MAX_FRAME, VERSION, receive, send

__all__ = ['MAX_FRAME', 'VERSION', 'receive', 'send']
