"""Stage 3 - chunk: split on paragraphs, keep character offsets so every fact has a verifiable location.

Chunks never overlap. A chunk is the unit of extraction and of provenance: every node and edge points at one
document, one chunk index and a quotation that must appear inside that chunk.
"""

import re
from dataclasses import dataclass

_PARAGRAPH = re.compile(r"\S[\s\S]*?(?=\n\s*\n|\s*\Z)")
_SENTENCE = re.compile(r"[^.!?\n]+(?:[.!?]+|$)")


@dataclass(frozen=True)
class Chunk:
    index: int
    start: int
    end: int
    text: str


def _pieces(paragraph: str, start: int, limit: int) -> list[tuple[int, int]]:
    """Spans of at most `limit` characters. Long paragraphs are split at sentence ends, then hard-cut."""
    if len(paragraph) <= limit:
        return [(start, start + len(paragraph))]
    spans: list[tuple[int, int]] = []
    for match in _SENTENCE.finditer(paragraph):
        s, e = start + match.start(), start + match.end()
        while e - s > limit:
            spans.append((s, s + limit))
            s += limit
        if e > s:
            spans.append((s, e))
    return spans


def chunk_text(text: str, max_chars: int = 800) -> list[Chunk]:
    if max_chars < 80:
        raise ValueError("max_chars must be at least 80")
    units: list[tuple[int, int]] = []
    for match in _PARAGRAPH.finditer(text):
        units.extend(_pieces(match.group(0), match.start(), max_chars))

    chunks: list[Chunk] = []
    current_start: int | None = None
    current_end = 0
    for start, end in units:
        if current_start is None:
            current_start, current_end = start, end
        elif end - current_start <= max_chars:
            current_end = end
        else:
            chunks.append(Chunk(len(chunks), current_start, current_end, text[current_start:current_end]))
            current_start, current_end = start, end
    if current_start is not None:
        chunks.append(Chunk(len(chunks), current_start, current_end, text[current_start:current_end]))
    return chunks
