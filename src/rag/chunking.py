"""Chunking strategies compared in the experiments.

- ``heading``: split on Markdown headings (MarkdownNodeParser), then split any
  section longer than ``chunk_size`` tokens with SentenceSplitter.
- ``window``: ignore structure, fixed-size token windows with overlap.

Both modes tag every chunk with the heading path in effect where it starts
(``section``), carried across page boundaries.
"""

from __future__ import annotations

import re
from bisect import bisect_right

from llama_index.core import Document
from llama_index.core.ingestion import run_transformations
from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
from llama_index.core.schema import TextNode, TransformComponent

from src.rag.config import CHUNKING_MODES
from src.rag.nltk_setup import ensure_nltk_data
from src.rag.parsers import ParsedPage

# LlamaIndex loads NLTK lazily, so this only has to precede the first splitter.
ensure_nltk_data()

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$")
_FENCE = re.compile(r"^(```|~~~)")
_SNIPPET_CHARS = 60


def build_transformations(mode: str, chunk_size: int, chunk_overlap: int) -> list[TransformComponent]:
    if mode not in CHUNKING_MODES:
        raise ValueError(f"Unknown chunking mode {mode!r}; expected one of {CHUNKING_MODES}")
    splitter = SentenceSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    if mode == "heading":
        return [MarkdownNodeParser(), splitter]
    return [splitter]


def chunk_pages(
    pages: list[ParsedPage],
    mode: str,
    chunk_size: int,
    chunk_overlap: int,
) -> list[TextNode]:
    """Chunk parsed pages in order. Returned nodes carry ``page`` and ``section``."""
    transformations = build_transformations(mode, chunk_size, chunk_overlap)
    stack: list[tuple[int, str]] = []
    nodes: list[TextNode] = []
    for page in pages:
        offsets, paths, stack_after = _heading_index(page.text, stack)
        start_path = _join(stack)
        doc = Document(text=page.text)
        cursor = 0
        for node in run_transformations([doc], transformations):
            text = node.get_content()
            if _is_heading_only(text):
                continue
            pos = page.text.find(text.strip()[:_SNIPPET_CHARS], cursor)
            if pos >= 0:
                cursor = pos
            i = bisect_right(offsets, cursor) - 1
            section = paths[i] if i >= 0 else start_path
            metadata = {"section": section}
            if page.page is not None:
                metadata["page"] = page.page
            nodes.append(TextNode(text=text, metadata=metadata))
        stack = stack_after
    return nodes


def _heading_index(
    text: str, stack: list[tuple[int, str]]
) -> tuple[list[int], list[str], list[tuple[int, str]]]:
    """Offsets of headings in ``text`` and the heading path after each one."""
    stack = list(stack)
    offsets: list[int] = []
    paths: list[str] = []
    in_fence = False
    pos = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if _FENCE.match(stripped):
            in_fence = not in_fence
        elif not in_fence and (m := _HEADING.match(stripped)):
            level, title = len(m.group(1)), _clean_title(m.group(2))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            offsets.append(pos)
            paths.append(_join(stack))
        pos += len(line)
    return offsets, paths, stack


def _clean_title(title: str) -> str:
    return re.sub(r"[*_`]+", "", title).strip()


def _join(stack: list[tuple[int, str]]) -> str:
    return " > ".join(title for _, title in stack)


def _is_heading_only(text: str) -> bool:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return all(_HEADING.match(line) for line in lines)
