"""What the person reads when a run ends: failures per the spec's table and the fixed refusal."""

from tnavigator.modules.agent.domain.values import FailureCode, RunTrigger

OFF_TOPIC_REPLY = (
    "Я помогаю только с маршрутом к цели: планом, шагами, сроками и поступлением. На другие темы не отвечаю."
)

_ROUTE_UNAVAILABLE = "Сейчас не удалось подготовить маршрут. Каталог и сохранённый план доступны"
_ANSWER_UNAVAILABLE = "Сейчас не удалось подготовить ответ. Каталог и сохранённый план доступны"
_GOALS_UNAVAILABLE = "Сейчас не удалось подобрать цели. Каталог и лента доступны, цель можно выбрать самому"
_UNAVAILABLE = {RunTrigger.CHAT: _ANSWER_UNAVAILABLE, RunTrigger.SUGGEST_GOALS: _GOALS_UNAVAILABLE}

_BY_CODE: dict[FailureCode, str] = {
    FailureCode.PLAN_INVALID: "Маршрут не прошёл проверку, поэтому я его не показываю. Прежний план остаётся в силе",
    FailureCode.PROFILE_REQUIRED: (
        "Сначала ответь на несколько вопросов о себе: класс или курс и сколько часов в неделю у тебя есть"
    ),
    FailureCode.GOAL_REQUIRED: "У тебя пока нет цели. Выбери её, и я построю маршрут",
    FailureCode.GOAL_UNREACHABLE: "Маршрут к этой цели сейчас не построить: ты не подходишь под условия самой цели",
    FailureCode.NOTHING_TO_EXPLAIN: "Не нашёл изменения плана, которое нужно объяснить. Сохранённый план доступен",
    FailureCode.NO_SUGGESTIONS: (
        "Пока не получилось подобрать цели по твоим отметкам. Отметь ещё несколько возможностей в ленте"
    ),
    FailureCode.UNGROUNDED_ANSWER: (
        "Не получилось подготовить ответ, в котором я уверен. Сроки и шаги видны на экране маршрута"
    ),
}


UNREACHABLE_ADVICE = "Поменяй это в профиле или выбери другую цель"


def unreachable_text(reasons: tuple[str, ...]) -> str:
    """Why no route to the goal can be built: the target, what stands in the way and what can be done."""
    return ". ".join(("Маршрут к этой цели сейчас не построить", *reasons, UNREACHABLE_ADVICE))


def failure_text(code: str | None, trigger: RunTrigger) -> str:
    """The line for the person. Unknown and technical reasons read as "the model is unavailable"."""
    try:
        known = _BY_CODE.get(FailureCode(code)) if code else None
    except ValueError:
        known = None
    if known:
        return known
    return _UNAVAILABLE.get(trigger, _ROUTE_UNAVAILABLE)


STRATEGY_NAMES = {
    "exams": "Через экзамены",
    "olympiads": "Через олимпиады",
    "combined": "Комбинированный",
    "custom": "Свой маршрут",
}
