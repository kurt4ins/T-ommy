"""Entry point of the background worker and the scheduler.

    taskiq worker tnavigator.worker:broker
    taskiq scheduler tnavigator.worker:scheduler

Importing this file must import every file that declares tasks, and every module's tables:
a task writes rows with foreign keys to tables of modules whose code it never imports.
"""

from taskiq import TaskiqEvents, TaskiqState

from tnavigator import analytics, models
from tnavigator.broker import broker, scheduler
from tnavigator.modules.accompaniment.infrastructure import tasks as accompaniment_tasks
from tnavigator.modules.agent.infrastructure import tasks as agent_tasks
from tnavigator.modules.catalog.infrastructure import tasks as catalog_tasks

__all__ = ["accompaniment_tasks", "agent_tasks", "broker", "catalog_tasks", "models", "ping", "scheduler"]


@broker.task(task_name="system.ping")
async def ping() -> str:
    """Checks that the queue and a worker are alive."""
    return "pong"


@broker.on_event(TaskiqEvents.WORKER_SHUTDOWN)
async def _flush_analytics(_: TaskiqState) -> None:
    """Sends the product analytics events still queued in this worker process."""
    analytics.shutdown()
