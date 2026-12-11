"""The real fetcher and the real model client, against local stand-ins for the network."""

import json
from typing import Any

import httpx
import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from tests.catalog.helpers import PAGE, add_source, extraction
from tnavigator.config import Settings
from tnavigator.modules.catalog.application.ports import ExtractionError, FetchError, RobotsDisallowedError
from tnavigator.modules.catalog.infrastructure import tasks
from tnavigator.modules.catalog.infrastructure.fetcher import HttpPageFetcher
from tnavigator.modules.catalog.infrastructure.llm import SYSTEM_PROMPT, OpenAIExtractor

ROBOTS = "User-agent: *\nDisallow: /private/\n\nUser-agent: TNavigatorBot\nDisallow: /not-for-us/\n"
AGENT = "TNavigatorBot/0.1 (test)"


class Site:
    """A site with a robots.txt and a few pages. Remembers what was asked."""

    def __init__(self, robots: str | int = ROBOTS) -> None:
        self.robots = robots
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        html = {"content-type": "text/html; charset=utf-8"}
        if request.url.path == "/robots.txt":
            return (
                httpx.Response(self.robots) if isinstance(self.robots, int) else httpx.Response(200, text=self.robots)
            )
        if request.url.path == "/broken":
            return httpx.Response(500)
        if request.url.path == "/file.pdf":
            return httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"})
        if request.url.path == "/moved":
            return httpx.Response(302, headers={"location": "/course"})
        if request.url.path == "/down":
            raise httpx.ConnectTimeout("no answer")
        return httpx.Response(200, text=PAGE, headers=html)

    @property
    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]


def fetcher_for(site: Site, delay: float = 0) -> HttpPageFetcher:
    return HttpPageFetcher(
        user_agent=AGENT, delay_seconds=delay, timeout_seconds=5, transport=httpx.MockTransport(site)
    )


async def test_page_is_loaded_after_reading_robots_once_and_with_our_name() -> None:
    site = Site()
    fetcher = fetcher_for(site)

    assert await fetcher.fetch("https://site.example/course") == PAGE
    assert await fetcher.fetch("https://site.example/moved") == PAGE

    assert site.paths == ["/robots.txt", "/course", "/moved", "/course"]
    assert {r.headers["user-agent"] for r in site.requests} == {AGENT}
    await fetcher.aclose()


@pytest.mark.parametrize(
    ("robots", "path"),
    [
        ("User-agent: *\nDisallow: /private/\n", "/private/page"),
        (ROBOTS, "/not-for-us/page"),  # rules addressed to us by name
    ],
)
async def test_page_closed_by_robots_is_never_requested(robots: str, path: str) -> None:
    site = Site(robots=robots)
    with pytest.raises(RobotsDisallowedError):
        await fetcher_for(site).fetch(f"https://site.example{path}")
    assert site.paths == ["/robots.txt"]


async def test_robots_answers_decide_what_is_allowed() -> None:
    assert await fetcher_for(Site(robots=404)).fetch("https://site.example/course") == PAGE  # no rules: allowed
    with pytest.raises(RobotsDisallowedError):
        await fetcher_for(Site(robots=403)).fetch("https://site.example/course")
    with pytest.raises(FetchError):  # the rules could not be read: do not guess
        await fetcher_for(Site(robots=503)).fetch("https://site.example/course")


@pytest.mark.parametrize(
    "url", ["https://site.example/broken", "https://site.example/file.pdf", "ftp://x/y", "courses"]
)
async def test_what_is_not_a_readable_page_is_a_fetch_error(url: str) -> None:
    with pytest.raises(FetchError):
        await fetcher_for(Site()).fetch(url)


async def test_network_failure_is_a_fetch_error() -> None:
    with pytest.raises(FetchError, match="ConnectTimeout"):
        await fetcher_for(Site()).fetch("https://site.example/down")


@pytest.mark.parametrize(("crawl_delay", "expected"), [("", 3), ("Crawl-delay: 7\n", 7), ("Crawl-delay: 1\n", 3)])
async def test_requests_to_one_site_are_spaced_out(
    monkeypatch: pytest.MonkeyPatch, crawl_delay: str, expected: int
) -> None:
    """Our own pause, or the site's Crawl-delay when it asks for a longer one."""
    pauses: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        pauses.append(seconds)

    monkeypatch.setattr("tnavigator.modules.catalog.infrastructure.fetcher.asyncio.sleep", fake_sleep)
    fetcher = fetcher_for(Site(robots=f"User-agent: *\n{crawl_delay}Disallow: /private/\n"), delay=3)

    await fetcher.fetch("https://site.example/course")
    await fetcher.fetch("https://site.example/course")

    assert len(pauses) == 2  # before each page; robots.txt itself was the first request to the site
    assert all(expected - 0.1 < pause <= expected for pause in pauses)


# The model ---------------------------------------------------------------------------------------


def model_answering(content: str | None, status: int = 200) -> tuple[OpenAIExtractor, list[dict[str, Any]]]:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append({"url": str(request.url), "auth": request.headers["authorization"], **json.loads(request.content)})
        if status != 200:
            return httpx2.Response(status, json={"error": {"message": "nope"}})
        body = {
            "id": "1",
            "object": "chat.completion",
            "created": 0,
            "model": "test-model",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        }
        return httpx2.Response(200, json=body)

    extractor = OpenAIExtractor(
        base_url="https://llm.example/v1",
        api_key="test-key",
        model="test-model",
        timeout_seconds=5,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    return extractor, seen


async def test_model_is_asked_for_json_with_the_page_and_the_closed_lists() -> None:
    extractor, seen = model_answering(json.dumps(extraction()))

    answer = await extractor.extract(
        "Текст страницы", source_url="https://a.example", source_kind="course", organization="Школа"
    )

    assert answer == extraction()
    [request] = seen
    assert (request["url"], request["auth"]) == ("https://llm.example/v1/chat/completions", "Bearer test-key")
    assert (request["model"], request["response_format"]) == ("test-model", {"type": "json_object"})
    system, user = request["messages"]
    assert system == {"role": "system", "content": SYSTEM_PROMPT}
    assert "Текст страницы" in user["content"]
    assert "https://a.example" in user["content"]
    for word in ("admission_without_exams", "extra_points", "next_stage", "olymp_informatics", "informatics"):
        assert word in SYSTEM_PROMPT


@pytest.mark.parametrize(("content", "status"), [("не JSON", 200), ("", 200), (None, 200), ("{}", 500), ("{}", 401)])
async def test_unusable_answers_are_extraction_errors(content: str | None, status: int) -> None:
    extractor, _ = model_answering(content, status)
    with pytest.raises(ExtractionError):
        await extractor.extract("Текст", source_url="https://a.example", source_kind="course", organization="Школа")


def test_extractor_exists_only_when_the_model_is_configured() -> None:
    assert OpenAIExtractor.from_settings(Settings(llm_api_key=None, llm_model=None)) is None
    assert OpenAIExtractor.from_settings(Settings(llm_api_key="k", llm_model=None)) is None
    assert (
        OpenAIExtractor.from_settings(Settings(llm_api_key="k", llm_model="m", llm_base_url="https://x/v1")) is not None
    )


# Tasks -------------------------------------------------------------------------------------------


async def test_without_a_model_the_periodic_task_queues_nothing(db_session: AsyncSession) -> None:
    source = await add_source(db_session)
    await db_session.commit()

    assert await tasks.crawl_due_sources() == 0
    assert await tasks.crawl_source(str(source.id)) == "llm_not_configured"
    await db_session.refresh(source)
    assert source.last_crawled_at is None


def test_crawl_is_scheduled_every_fifteen_minutes() -> None:
    assert tasks.crawl_due_sources.labels["schedule"] == [{"cron": "*/15 * * * *"}]
    assert tasks.crawl_source.task_name == "catalog.crawl_source"
