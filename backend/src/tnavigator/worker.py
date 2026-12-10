"""Entry point of the background worker and the scheduler.

    taskiq worker tnavigator.worker:broker
    taskiq scheduler tnavigator.worker:scheduler

Importing this file must import every file that declares tasks.
"""

from tnavigator.broker import broker, scheduler

__all__ = ["broker", "ping", "scheduler"]


@broker.task(task_name="system.ping")
async def ping() -> str:
    """Checks that the queue and a worker are alive."""
    return "pong"
