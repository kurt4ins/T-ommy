"""Loading pages of sources politely: robots.txt is obeyed, requests to one site are spaced out, no logins."""

import asyncio
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from tnavigator.modules.catalog.application.ports import FetchError, RobotsDisallowedError

HTTP_OK = 200
HTTP_CLIENT_ERRORS = range(400, 500)
HTTP_ACCESS_DENIED = frozenset({401, 403})


class HttpPageFetcher:
    """``PageFetcher`` over HTTP. One instance serves one crawl run and remembers robots.txt per site."""

    def __init__(
        self,
        *,
        user_agent: str,
        delay_seconds: float,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._user_agent = user_agent
        self._delay = delay_seconds
        self._client = httpx.AsyncClient(
            headers={"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml"},
            timeout=timeout_seconds,
            follow_redirects=True,
            transport=transport,
        )
        self._robots: dict[str, RobotFileParser] = {}
        self._last_request: dict[str, float] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch(self, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise FetchError(f"not a web address: {url}")
        site = f"{parts.scheme}://{parts.netloc}"
        robots = await self._robots_for(site)
        if not robots.can_fetch(self._user_agent, url):
            raise RobotsDisallowedError(f"robots.txt of {parts.netloc} does not allow {parts.path or '/'}")
        crawl_delay = robots.crawl_delay(self._user_agent)
        response = await self._get(site, url, delay=max(self._delay, float(crawl_delay or 0)))
        if response.status_code != HTTP_OK:
            raise FetchError(f"{url} answered {response.status_code}")
        if "html" not in response.headers.get("content-type", "html"):
            raise FetchError(f"{url} is not an HTML page")
        return response.text

    async def _robots_for(self, site: str) -> RobotFileParser:
        if site not in self._robots:
            parser = RobotFileParser()
            response = await self._get(site, f"{site}/robots.txt", delay=self._delay)
            if response.status_code == HTTP_OK:
                parser.parse(response.text.splitlines())
            elif response.status_code in HTTP_ACCESS_DENIED:
                parser.parse(["User-agent: *", "Disallow: /"])
            elif response.status_code in HTTP_CLIENT_ERRORS:
                parser.parse([])  # no robots.txt: nothing is forbidden
            else:
                raise FetchError(f"robots.txt of {site} answered {response.status_code}")
            self._robots[site] = parser
        return self._robots[site]

    async def _get(self, site: str, url: str, *, delay: float) -> httpx.Response:
        wait = self._last_request.get(site, float("-inf")) + delay - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            return await self._client.get(url)
        except httpx.HTTPError as error:
            raise FetchError(f"{url}: {error.__class__.__name__}") from error
        finally:
            self._last_request[site] = time.monotonic()
