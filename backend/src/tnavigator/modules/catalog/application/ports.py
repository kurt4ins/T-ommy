"""The outside world the crawler depends on: pages of sources and a language model.

Both are unavailable in tests, so each has a second, fake implementation there.
"""

from typing import Protocol


class FetchError(Exception):
    """The page could not be loaded."""


class RobotsDisallowedError(FetchError):
    """The site's robots.txt does not allow the page to be read."""


class ExtractionError(Exception):
    """The model did not answer or answered with something unusable."""


class PageFetcher(Protocol):
    async def fetch(self, url: str) -> str:
        """HTML of the page. Raises ``FetchError``."""
        ...


class Extractor(Protocol):
    async def extract(self, page_text: str, *, source_url: str, source_kind: str, organization: str) -> object:
        """One independent extraction run: the parsed JSON answer of the model. Raises ``ExtractionError``."""
        ...
