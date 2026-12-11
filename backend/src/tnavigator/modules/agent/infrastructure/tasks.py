"""Background tasks of the agent: a run goes through its graph in the worker."""

import logging
import uuid

from tnavigator.broker import broker
from tnavigator.config import get_settings
from tnavigator.db import session_scope
from tnavigator.modules.agent.application import runs
from tnavigator.modules.agent.application.ports import ChatModel
from tnavigator.modules.agent.infrastructure.llm import OpenAIChatModel

logger = logging.getLogger(__name__)


def build_model() -> ChatModel | None:
    """The model from settings. Tests replace this function with one that returns a scripted model."""
    return OpenAIChatModel.from_settings(get_settings())


@broker.task(task_name="agent.execute_run")
async def execute_run(run_id: str) -> str:
    """Runs one queued run. Safe to deliver twice: a run that is not queued is left alone."""
    model = build_model()
    if model is None:
        logger.warning("The language model is not configured (TNAV_LLM_API_KEY, TNAV_LLM_MODEL): the run is refused")
    try:
        status = await runs.execute_run(uuid.UUID(run_id), model, scope=session_scope)
    finally:
        if isinstance(model, OpenAIChatModel):
            await model.aclose()
    logger.info("Agent run %s: %s", run_id, status)
    return status


@broker.task(task_name="agent.fail_stale_runs", schedule=[{"cron": "* * * * *"}])
async def fail_stale_runs() -> int:
    """Every minute: closes runs whose worker is gone, so that nobody waits for an answer forever."""
    return await runs.fail_stale_runs(session_scope)
