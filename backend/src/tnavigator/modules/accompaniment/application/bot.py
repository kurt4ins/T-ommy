"""What the bot does with what a person sends it: linking by code and answers to "how did it go"."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.errors import ConflictError
from tnavigator.modules.accompaniment.application import events
from tnavigator.modules.accompaniment.domain import messages
from tnavigator.modules.accompaniment.domain.messages import BotMessage
from tnavigator.modules.accompaniment.domain.values import EventOrigin, EventType
from tnavigator.modules.accounts import interface as accounts
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.profile import interface as profile


async def start(session: AsyncSession, chat_id: int, code: str | None) -> BotMessage:
    """``/start <code>`` links the chat to the account the code was issued for."""
    if not code:
        linked = await accounts.find_user_id_by_telegram_chat(session, chat_id) is not None
        return BotMessage(messages.START_LINKED if linked else messages.START_NOT_LINKED)
    try:
        await accounts.link_telegram(session, code=code, chat_id=chat_id)
    except accounts.TelegramLinkCodeInvalidError:
        return BotMessage(messages.LINK_CODE_INVALID)
    except accounts.TelegramChatTakenError:
        return BotMessage(messages.CHAT_TAKEN)
    return BotMessage(messages.LINKED)


async def _own_step(session: AsyncSession, user_id: uuid.UUID, step_id: uuid.UUID) -> planning.PlanStep | None:
    """The step, if it belongs to this person. Somebody else's step looks exactly like a missing one."""
    step = await planning.get_step(session, step_id)
    if step is None or await planning.get_plan_owner(session, step.plan_id) != user_id:
        return None
    return step


async def _mark(
    session: AsyncSession,
    user_id: uuid.UUID,
    step: planning.PlanStep,
    status: planning.StepStatus,
    result: str | None = None,
) -> bool:
    """Writes the outcome through planning. ``False`` means it was already there: no second event."""
    try:
        changed = await planning.set_step_status(
            session, step.id, status, result={"result": result} if result else None
        )
    except ConflictError:
        # Planning refuses to reopen a finished step or to overwrite a recorded result.
        return False
    if changed:
        await events.record_event(
            session,
            type=EventType.STEP_RESULT,
            origin=EventOrigin.USER,
            user_id=user_id,
            step_id=step.id,
            opportunity_id=step.opportunity_id,
            payload={"status": status.value, "previous_status": step.status.value, "result": result, "via": "telegram"},
        )
    return changed


async def _acting_step(
    session: AsyncSession, chat_id: int, data: str | None
) -> tuple[str, uuid.UUID, planning.PlanStep] | str:
    """Who pressed what on which step, or the text explaining why the tap cannot be handled."""
    parsed = messages.parse_callback(data)
    if parsed is None:
        return messages.UNKNOWN_BUTTON
    action, step_id = parsed
    user_id = await accounts.find_user_id_by_telegram_chat(session, chat_id)
    if user_id is None:
        return messages.NOT_LINKED
    step = await _own_step(session, user_id, step_id)
    if step is None:
        return messages.STEP_NOT_FOUND
    return action, user_id, step


async def _give_feedback(
    session: AsyncSession, user_id: uuid.UUID, step: planning.PlanStep, feedback: str
) -> BotMessage:
    if step.status is not planning.StepStatus.DONE:
        return BotMessage(messages.FEEDBACK_NOT_DONE)
    await planning.set_step_status(session, step.id, step.status, feedback=planning.StepFeedback(feedback))
    await profile.apply_step_feedback(
        session, user_id, step_id=step.id, feedback=feedback, planned_hours=step.hours_planned
    )
    return BotMessage(messages.FEEDBACK_SAVED)


async def press(session: AsyncSession, chat_id: int, data: str | None) -> BotMessage:
    """A tap on a button under one of the bot's messages. The reply replaces that message."""
    acting = await _acting_step(session, chat_id, data)
    if isinstance(acting, str):
        return BotMessage(acting)
    action, user_id, step = acting

    if action in messages.FEEDBACK_BY_ACTION:
        return await _give_feedback(session, user_id, step, messages.FEEDBACK_BY_ACTION[action])
    if action == messages.ACTION_ASK_RESULT:
        if step.status is planning.StepStatus.DONE:
            return BotMessage(messages.ALREADY_MARKED)
        return messages.ask_result(step.title, step.id)

    failed = action == messages.ACTION_FAILED
    result = messages.RESULT_BY_ACTION.get(action)
    status = planning.StepStatus.FAILED if failed else planning.StepStatus.DONE
    if not await _mark(session, user_id, step, status, result):
        return BotMessage(messages.ALREADY_MARKED)
    return messages.marked_failed(step.title) if failed else messages.marked_done(step.title, step.id, result)
