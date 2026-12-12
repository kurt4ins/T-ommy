"""Taskiq broker for background work: crawling, agent runs, reminders, event processing.

Declare a task in a module's ``infrastructure/tasks.py`` with ``@broker.task`` and add
that file to ``tnavigator.worker`` so the worker and the scheduler load it.
"""

from taskiq import AsyncBroker, InMemoryBroker, TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource
from taskiq_redis import RedisAsyncResultBackend, RedisStreamBroker

from tnavigator.config import get_settings

RESULT_TTL_SECONDS = 60 * 60


def _build_broker() -> AsyncBroker:
    settings = get_settings()
    if settings.environment == "test":
        # Runs tasks in the same process, so tests need no Redis.
        return InMemoryBroker()
    result_backend: RedisAsyncResultBackend[object] = RedisAsyncResultBackend(
        settings.redis_url, result_ex_time=RESULT_TTL_SECONDS
    )
    # A stream broker acknowledges messages: a task is redelivered if the worker dies mid-run.
    return RedisStreamBroker(settings.redis_url).with_result_backend(result_backend)


broker = _build_broker()

# Periodic tasks are declared with ``@broker.task(schedule=[{"cron": "..."}])``.
scheduler = TaskiqScheduler(broker, sources=[LabelScheduleSource(broker)])
