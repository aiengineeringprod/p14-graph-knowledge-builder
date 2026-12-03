"""Stage 1 - load: accept bytes, enforce type, size and encoding rules, never trust the file name.

HTML is reduced to visible text before any model sees it. Scripts and styles are dropped entirely.
"""

import re
from dataclasses import dataclass
from html.parser import HTMLParser

from ..contracts import PipelineFailure

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".txt": "text",
    ".md": "markdown",
    ".markdown": "markdown",
    ".html": "html",
    ".htm": "html",
}
_UNSAFE_NAME_CHARS = re.compile(r"[^A-Za-z0-9 ._-]")


@dataclass(frozen=True)
class LoadedDocument:
    filename: str
    kind: str  # text | markdown | html
    text: str  # decoded UTF-8 with HTML tags removed where applicable


class _VisibleText(HTMLParser):
    _HIDDEN = frozenset({"script", "style", "template"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ARG002
        if tag in self._HIDDEN:
            self._hidden_depth += 1
        elif tag in {"p", "div", "br", "li", "h1", "h2", "h3", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._HIDDEN and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    parser = _VisibleText()
    parser.feed(markup)
    parser.close()
    return "".join(parser.parts)


def sanitize_filename(raw: str) -> str:
    """Keep only the final path segment with safe characters. Reject unknown extensions."""
    leaf = re.split(r"[\\/]", raw)[-1]
    name = _UNSAFE_NAME_CHARS.sub("_", leaf).strip(" .")
    if not name:
        raise PipelineFailure("FILENAME_INVALID", "Filename has no usable characters")
    extension = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in ALLOWED_EXTENSIONS:
        raise PipelineFailure("UNSUPPORTED_FILE_TYPE", "Allowed types: .txt, .md, .markdown, .html, .htm")
    return name[:255]


def load_document(filename: str, data: bytes, max_bytes: int) -> LoadedDocument:
    name = sanitize_filename(filename)
    if len(data) > max_bytes:
        raise PipelineFailure("DOCUMENT_TOO_LARGE", f"Limit is {max_bytes} bytes")
    if b"\x00" in data:
        raise PipelineFailure("BINARY_CONTENT_REJECTED", "NUL bytes indicate binary content")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PipelineFailure("ENCODING_INVALID", "Content must be UTF-8 text") from exc
    kind = ALLOWED_EXTENSIONS["." + name.rsplit(".", 1)[-1].lower()]
    if kind == "html":
        text = html_to_text(text)
    text = text.replace("\r\n", "\n")
    if not text.strip():
        raise PipelineFailure("EMPTY_DOCUMENT", "Document has no text")
    return LoadedDocument(filename=name, kind=kind, text=text)
