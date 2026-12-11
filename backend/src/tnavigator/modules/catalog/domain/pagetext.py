"""Turning a fetched page into the text the extraction and the checks work with."""

import hashlib
import re
from html.parser import HTMLParser

_SKIPPED_TAGS = frozenset({"script", "style", "noscript", "template", "svg", "head"})
_BLOCK_TAGS = frozenset(
    {"p", "div", "br", "li", "ul", "ol", "tr", "td", "th", "table", "section", "article", "header", "footer"}
    | {"h1", "h2", "h3", "h4", "h5", "h6"}
)
_WHITESPACE = re.compile(r"\s+")
_DASHES = str.maketrans({"–": "-", "—": "-", "−": "-", "‑": "-", "«": '"', "»": '"', "“": '"', "”": '"', "ё": "е"})


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self.parts.append(data)


def visible_text(html: str) -> str:
    """Text a person sees on the page: no scripts, styles or markup, one line per block."""
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    lines = (_WHITESPACE.sub(" ", line).strip() for line in "".join(parser.parts).split("\n"))
    return "\n".join(line for line in lines if line)


def content_hash(text: str) -> str:
    """Hash of the visible text, so that tokens and scripts changing on every load do not count as a change."""
    return hashlib.sha256(text.encode()).hexdigest()


def normalize(text: str) -> str:
    """Form used for "is it literally on the page" comparisons: case, spacing and dash variants do not matter."""
    return _WHITESPACE.sub(" ", text.lower().translate(_DASHES)).strip()
