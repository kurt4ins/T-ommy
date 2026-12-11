"""Background tasks of the catalog: the crawler."""

import logging
import uuid
from datetime import UTC, datetime

from tnavigator.broker import broker
from tnavigator.config import get_settings
from tnavigator.db import session_scope
from tnavigator.modules.catalog.application import crawl
from tnavigator.modules.catalog.infrastructure.fetcher import HttpPageFetcher
from tnavigator.modules.catalog.infrastructure.llm import OpenAIExtractor

logger = logging.getLogger(__name__)


@broker.task(task_name="catalog.crawl_source")
async def crawl_source(source_id: str) -> str:
    """Visits one source. Returns the status of the visit."""
    settings = get_settings()
    extractor = OpenAIExtractor.from_settings(settings)
    if extractor is None:
        logger.warning("The language model is not configured (TNAV_LLM_API_KEY, TNAV_LLM_MODEL): nothing is crawled")
        return "llm_not_configured"
    fetcher = HttpPageFetcher(
        user_agent=settings.crawler_user_agent,
        delay_seconds=settings.crawler_delay_seconds,
        timeout_seconds=settings.crawler_timeout_seconds,
    )
    try:
        async with session_scope() as session:
            report = await crawl.crawl_source(
                session, uuid.UUID(source_id), fetcher=fetcher, extractor=extractor, now=datetime.now(UTC)
            )
    finally:
        await fetcher.aclose()
        await extractor.aclose()
    logger.info("Source %s: %s", source_id, report)
    return report.status


@broker.task(task_name="catalog.crawl_due", schedule=[{"cron": "*/15 * * * *"}])
async def crawl_due_sources() -> int:
    """Every 15 minutes: queues the sources whose interval has passed. Returns how many were queued."""
    settings = get_settings()
    if OpenAIExtractor.from_settings(settings) is None:
        logger.warning("The language model is not configured (TNAV_LLM_API_KEY, TNAV_LLM_MODEL): nothing is crawled")
        return 0
    async with session_scope() as session:
        source_ids = await crawl.due_source_ids(session, datetime.now(UTC))
    for source_id in source_ids:
        await crawl_source.kiq(str(source_id))
    return len(source_ids)
