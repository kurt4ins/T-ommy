"""Entry point of the background worker and the scheduler.

    taskiq worker tnavigator.worker:broker
    taskiq scheduler tnavigator.worker:scheduler

Importing this file must import every file that declares tasks.
"""

from tnavigator.broker import broker, scheduler
from tnavigator.modules.accompaniment.infrastructure import tasks as accompaniment_tasks

__all__ = ["accompaniment_tasks", "broker", "ping", "scheduler"]


@broker.task(task_name="system.ping")
async def ping() -> str:
    """Checks that the queue and a worker are alive."""
    return "pong"
