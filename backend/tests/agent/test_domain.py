"""Rules of the agent that need no database: the facts guard, the ceiling of a run, the words of a failure."""

import pytest

from tnavigator.modules.agent.application.loop import parse_object
from tnavigator.modules.agent.domain.grounding import FactLedger, jargon
from tnavigator.modules.agent.domain.limits import Budget, LimitExceededError, RunFailedError, RunLimits
from tnavigator.modules.agent.domain.texts import OFF_TOPIC_REPLY, failure_text
from tnavigator.modules.agent.domain.values import FailureCode, RunTrigger

TOOL_RESULT = {
    "id": "0b6f1a52-1111-4222-8333-123456789abc",
    "title": "Олимпиада ИТМО, 11 класс",
    "registration_deadline": "2026-09-25",
    "hours_per_week": 7.5,
    "total_hours": 1200,
    "shared_step_share": 0.67,
    "passing_score": 297,
    "outcomes": [{"type": "bonus_points", "points": 10}],
    "confirmed": True,
    "note": None,
}


def ledger(*results: object, said: str = "") -> FactLedger:
    facts = FactLedger()
    for result in results:
        facts.add(result)
    if said:
        facts.add_text(said)
    return facts


@pytest.mark.parametrize(
    "text",
    [
        "Регистрация закрывается 25 сентября 2026 года, нужно 7,5 часа в неделю.",
        "Регистрация до 25.09.2026, проходной балл 297.",
        "Дедлайн 2026-09-25. Всего 1 200 часов.",
        "Срок: 25 сентября. Общих шагов 67%.",
        "За олимпиаду дают 10 баллов, это 11 класс.",
        "Точных цифр по этой программе у меня нет.",
        "1. Запишись на олимпиаду\n2. Готовься по 7.5 часа",
    ],
)
def test_text_that_quotes_only_tool_results_passes(text: str) -> None:
    assert ledger(TOOL_RESULT).violations(text) == []


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Проходной балл 310.", ["число 310"]),
        ("Регистрация до 30 сентября 2026 года.", ["дата 30 сентября 2026"]),
        ("Регистрация до 25 сентября 2027 года.", ["дата 25 сентября 2027"]),
        ("Дедлайн 26.09.2026.", ["дата 26.09.2026"]),
        ("Нужно 9 часов в неделю, а всего 1 500 часов.", ["число 1 500", "число 9"]),
        ("Победителей берут без вступительных испытаний.", ["льгота «без вступительных испытаний»"]),
        ("Это даст БВИ.", ["льгота «без вступительных испытаний»"]),
        ("Проходной 310, повторяю: 310.", ["число 310"]),
    ],
)
def test_number_date_or_benefit_that_no_tool_returned_is_found(text: str, found: list[str]) -> None:
    assert ledger(TOOL_RESULT).violations(text) == found


def test_admission_without_exams_may_be_named_when_a_tool_returned_it() -> None:
    facts = ledger({"outcomes": [{"type": "admission_without_exams", "subject": "informatics"}]})

    assert facts.violations("Победа даёт поступление без вступительных испытаний (БВИ).") == []


def test_digits_of_an_identifier_are_not_facts() -> None:
    facts = ledger(
        {"id": "0b6f1a52-1111-4222-8333-123456789abc", "suggestion": "0b6f1a52-1111-4222-8333-123456789abc:2"}
    )

    assert facts.violations("Осталось 1111 часов и 2 шага.") == ["число 1111", "число 2"]


def test_what_the_person_wrote_themselves_may_be_repeated() -> None:
    facts = ledger(TOOL_RESULT, said="Я заболела до 3 марта и могу только 4 часа")

    assert facts.violations("Поняла: до 3 марта у тебя 4 часа в неделю.") == []
    assert facts.violations("Поняла: до 5 марта.") == ["дата 5 марта"]


def test_booleans_and_empty_values_add_nothing() -> None:
    facts = ledger({"confirmed": True, "count": None, "nested": [False, {"deep": [3]}]})

    assert facts.numbers == {"3"}
    assert facts.violations("Ровно 1 шаг.") == ["число 1"]


# --- the ceiling of a run ------------------------------------------------------------------------------

LIMITS = RunLimits(max_model_calls=3, max_tokens=1000, max_seconds=60, stage_max_steps=6, repair_attempts=1)


def test_budget_lets_calls_through_until_the_ceiling() -> None:
    budget = Budget(LIMITS)
    for _ in range(3):
        budget.before_model_call(elapsed_seconds=1)
        budget.after_model_call(100, 20)

    assert (budget.model_calls, budget.tokens_in, budget.tokens_out) == (3, 300, 60)
    with pytest.raises(LimitExceededError, match="model calls: 3"):
        budget.before_model_call(elapsed_seconds=1)


def test_budget_stops_on_tokens_and_on_time() -> None:
    spent = Budget(LIMITS)
    spent.after_model_call(900, 100)
    with pytest.raises(LimitExceededError, match="tokens: 1000"):
        spent.before_model_call(elapsed_seconds=1)

    with pytest.raises(LimitExceededError, match="seconds: 60") as late:
        Budget(LIMITS).before_model_call(elapsed_seconds=60)
    assert late.value.code is FailureCode.LIMIT_EXCEEDED
    assert isinstance(late.value, RunFailedError)


# --- words for the person ---------------------------------------------------------------------------------


def test_failure_is_told_by_the_specs_table() -> None:
    route = "Сейчас не удалось подготовить маршрут. Каталог и сохранённый план доступны"
    reply = "Сейчас не удалось подготовить ответ. Каталог и сохранённый план доступны"
    goals = "Сейчас не удалось подобрать цели. Каталог и лента доступны, цель можно выбрать самому"

    assert failure_text("plan_invalid", RunTrigger.BUILD) == (
        "Маршрут не прошёл проверку, поэтому я его не показываю. Прежний план остаётся в силе"
    )
    # Technical reasons are not shown: the person reads that the result is unavailable and what still works.
    for code in ("model_unavailable", "limit_exceeded", "bad_reply", "worker_lost", "что-то новое", None):
        assert failure_text(code, RunTrigger.BUILD) == route
        assert failure_text(code, RunTrigger.REPLAN) == route
        assert failure_text(code, RunTrigger.CHAT) == reply
        assert failure_text(code, RunTrigger.SUGGEST_GOALS) == goals
    assert "маршрутом к цели" in OFF_TOPIC_REPLY


def test_every_failure_text_passes_the_facts_guard() -> None:
    empty = FactLedger()
    for code in FailureCode:
        for trigger in RunTrigger:
            assert empty.violations(failure_text(code.value, trigger)) == []


# --- the model's reply as an object ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ['{"intent": "question"}', 'Вот ответ:\n```json\n{"intent": "question"}\n```', '  {"intent":\n"question"} и всё'],
)
def test_json_object_is_found_with_words_and_fences_around_it(text: str) -> None:
    assert parse_object(text) == {"intent": "question"}


@pytest.mark.parametrize("text", [None, "", "Просто слова", "[1, 2]", "{не json}", "} {"])
def test_reply_without_an_object_is_not_an_object(text: str | None) -> None:
    assert parse_object(text) is None


# --- plain words -------------------------------------------------------------------------------------


def test_tool_output_copied_into_words_is_caught() -> None:
    text = (
        "3 шага; в неделю запланировано 0 часов при ёмкости 8, деньги 0, доля общих шагов 1.0, "
        "steps_with_unknown_hours: 3, note None"
    )

    assert jargon(text, {"steps_with_unknown_hours"}) == [
        "служебное имя «steps_with_unknown_hours»",
        "служебное значение «None»",
        "служебное слово «ёмкости»: скажи «у тебя N часов в неделю»",
        "доля «1.0»: скажи в процентах или словами",
        "«деньги 0»: скажи «бесплатно»",
        "«0 часов»: если часы неизвестны, так и скажи",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Все три шага общие для трёх вузов, бесплатно, у тебя 8 часов в неделю.",
        "Готовься по 7,5 часа в неделю, общих шагов 67%, регистрация до 1.10.",
        "Правила приёма: https://abit.itmo.ru/rules_2027/bachelor_admission",
        "Часы на подготовку пока не оценены, 10 часов в неделю хватит с запасом.",
    ],
)
def test_plain_words_pass(text: str) -> None:
    assert jargon(text, {"rules_2027", "bachelor_admission"}) == []


def test_a_code_the_tools_never_named_as_a_field_is_not_jargon() -> None:
    assert jargon("Цель: поступить на hse_se") == []
