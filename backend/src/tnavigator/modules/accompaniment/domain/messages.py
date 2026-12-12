"""Everything the bot says, and the buttons under its messages. Russian, informal "ты", no emoji."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from tnavigator.modules.accompaniment.domain.impact import ChangeOutcome, event_head

MAX_CALLBACK_BYTES = 64  # Telegram's limit for the data of an inline button

ACTION_DONE = "d"
ACTION_FAILED = "f"
ACTION_ASK_RESULT = "r"
ACTION_RESULT_PARTICIPANT = "p"
ACTION_RESULT_PRIZE_WINNER = "z"
ACTION_RESULT_WINNER = "w"
ACTION_FEEDBACK_EASY = "e"
ACTION_FEEDBACK_OK = "o"
ACTION_FEEDBACK_HARD = "h"

RESULT_BY_ACTION = {
    ACTION_RESULT_PARTICIPANT: "participant",
    ACTION_RESULT_PRIZE_WINNER: "prize_winner",
    ACTION_RESULT_WINNER: "winner",
}
FEEDBACK_BY_ACTION = {ACTION_FEEDBACK_EASY: "easy", ACTION_FEEDBACK_OK: "ok", ACTION_FEEDBACK_HARD: "hard"}
RESULT_LABELS = {"participant": "участник", "prize_winner": "призёр", "winner": "победитель"}

_MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Button:
    text: str
    data: str


type Keyboard = tuple[tuple[Button, ...], ...]


@dataclass(frozen=True, slots=True)
class BotMessage:
    text: str
    keyboard: Keyboard = ()


def callback_data(action: str, step_id: uuid.UUID) -> str:
    return f"{action}:{step_id}"


def parse_callback(data: str | None) -> tuple[str, uuid.UUID] | None:
    """``None`` for anything the bot did not produce itself."""
    if not data or len(data.encode()) > MAX_CALLBACK_BYTES:
        return None
    action, _, raw_id = data.partition(":")
    known = {ACTION_DONE, ACTION_FAILED, ACTION_ASK_RESULT, *RESULT_BY_ACTION, *FEEDBACK_BY_ACTION}
    if action not in known:
        return None
    try:
        return action, uuid.UUID(raw_id)
    except ValueError:
        return None


def human_date(day: date) -> str:
    return f"{day.day} {_MONTHS[day.month - 1]}"


def _hours(hours: int) -> str:
    return f"{hours} ч"


# Linking

LINKED = (
    "Готово, Telegram привязан. Буду напоминать о дедлайнах за 7 дней и за день, "
    "по понедельникам присылать план на неделю и сразу сообщать, если условия изменились."
)
LINK_CODE_INVALID = "Код не подошёл или устарел. Открой профиль в Т-Навигаторе и нажми «Привязать Telegram» ещё раз."
CHAT_TAKEN = "Этот Telegram уже привязан к другому аккаунту. Отвяжи его там и попробуй снова."
START_NOT_LINKED = (
    "Это бот Т-Навигатора. Чтобы получать напоминания, открой профиль на сайте и нажми «Привязать Telegram»."
)
START_LINKED = "Ты на связи. Напомню о дедлайнах и спрошу, как всё прошло."
HELP = (
    "Я напоминаю о дедлайнах твоего плана за 7 дней и за день, по понедельникам присылаю план на неделю "
    "и сообщаю, если условия изменились. После дедлайна спрошу, как всё прошло. "
    "Частоту и тихие часы можно настроить в профиле на сайте."
)
NOT_LINKED = "Сначала привяжи Telegram в профиле на сайте."
STEP_NOT_FOUND = "Не нашёл этот шаг в твоём плане. Возможно, план изменился."
ALREADY_MARKED = "Этот шаг уже отмечен."
UNKNOWN_BUTTON = "Эта кнопка устарела. Открой план на сайте."
FEEDBACK_SAVED = "Спасибо, учту это в следующих шагах."
FEEDBACK_NOT_DONE = "Оценить можно только выполненный шаг."


# Keyboards


def result_request_keyboard(step_id: uuid.UUID) -> Keyboard:
    return (
        (
            Button("Сделал", callback_data(ACTION_DONE, step_id)),
            Button("Не сделал", callback_data(ACTION_FAILED, step_id)),
        ),
        (Button("Ввести результат", callback_data(ACTION_ASK_RESULT, step_id)),),
    )


def result_choice_keyboard(step_id: uuid.UUID) -> Keyboard:
    return (
        tuple(
            Button(RESULT_LABELS[result].capitalize(), callback_data(action, step_id))
            for action, result in RESULT_BY_ACTION.items()
        ),
    )


def feedback_keyboard(step_id: uuid.UUID) -> Keyboard:
    return (
        (
            Button("Легко", callback_data(ACTION_FEEDBACK_EASY, step_id)),
            Button("Нормально", callback_data(ACTION_FEEDBACK_OK, step_id)),
            Button("Тяжело", callback_data(ACTION_FEEDBACK_HARD, step_id)),
        ),
    )


# Reminders


def deadline_in_week(title: str, deadline_on: date) -> BotMessage:
    return BotMessage(f"Через 7 дней дедлайн: {title}. Срок {human_date(deadline_on)}.")


def deadline_tomorrow(title: str, deadline_on: date) -> BotMessage:
    return BotMessage(f"Завтра дедлайн: {title}. Срок {human_date(deadline_on)}.")


def result_request(title: str, deadline_on: date, step_id: uuid.UUID) -> BotMessage:
    return BotMessage(
        f"Дедлайн прошёл {human_date(deadline_on)}: {title}. Как всё прошло?", result_request_keyboard(step_id)
    )


def ask_result(title: str, step_id: uuid.UUID) -> BotMessage:
    return BotMessage(f"Какой результат: {title}?", result_choice_keyboard(step_id))


def marked_done(title: str, step_id: uuid.UUID, result: str | None = None) -> BotMessage:
    head = f"Записал результат «{RESULT_LABELS[result]}»: {title}." if result else f"Отметил как сделанное: {title}."
    return BotMessage(f"{head} Как далось?", feedback_keyboard(step_id))


def marked_failed(title: str) -> BotMessage:
    return BotMessage(
        f"Записал, что не получилось: {title}. Всё, что уже сделано, сохранится. "
        "Если план нужно изменить, предложу новый вариант."
    )


@dataclass(frozen=True, slots=True)
class DigestStep:
    title: str
    hours_planned: int
    deadline_on: date | None


def weekly_digest(this_week: Sequence[DigestStep], upcoming: Sequence[DigestStep]) -> BotMessage | None:
    """``None`` when there is nothing to say: an empty digest is not sent."""
    if not this_week and not upcoming:
        return None
    lines = ["План на неделю"]
    if this_week:
        lines += ["", "В работе:"]
        lines += [f"• {step.title}, {_hours(step.hours_planned)}" for step in this_week]
    if upcoming:
        lines += ["", "Ближайшие дедлайны:"]
        lines += [f"• {human_date(step.deadline_on)}: {step.title}" for step in upcoming if step.deadline_on]
    return BotMessage("\n".join(lines))


_CHANGE_TAILS = {
    ChangeOutcome.PROPOSED: (
        "Я пересобрал план с учётом этого, всё сделанное сохранено. "
        "Открой план на сайте: там видно, что изменится, и новую версию можно принять или отклонить."
    ),
    ChangeOutcome.AUTO_APPLIED: "Изменились только даты, поэтому план уже обновлён. Новые сроки смотри на сайте.",
    ChangeOutcome.NO_CHANGE: "Шаги твоего плана остаются прежними.",
    ChangeOutcome.FAILED: (
        "Перестроить план автоматически не получилось, поэтому действует прежняя версия. "
        "Открой план на сайте, чтобы решить, что делать дальше."
    ),
}


def change_notice(event_type: str, summary: str | None, outcome: ChangeOutcome | None = None) -> BotMessage:
    """Sent at once when conditions change. ``summary`` is the producer's one-line description, if it gave one.

    ``outcome`` says what the rebuild did to the person's plan; without it the notice only points to the site.
    """
    head = event_head(event_type)
    body = f"{head}: {summary.rstrip('.')}." if summary else f"{head}."
    tail = _CHANGE_TAILS[outcome] if outcome else "Открой план на сайте, чтобы посмотреть, что это меняет."
    return BotMessage(f"{body} {tail}")
