"""Whether the opportunity a goal leads to can be taken by the person at all, and why not, in words.

Some requirements of the target itself no step of a plan can close: the region, the track, the grade,
the format, the money, the hours. When every variant of a goal is stopped by one of them, no route
can be built, and the person needs to hear which of their answers stands in the way before anything
is built, not a refusal after it.
"""

from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

from tnavigator.modules.planning.domain.facts import (
    REQUIREMENT_GRADE,
    REQUIREMENT_MONEY,
    REQUIREMENT_REGION,
    REQUIREMENT_RESULT,
    REQUIREMENT_TIME,
    STATUS_PUBLISHED,
    OpportunityFacts,
    Person,
)
from tnavigator.modules.planning.domain.ownprep import subject_name
from tnavigator.modules.planning.domain.requirements import Unmet, movable, unmet_personal

_TRACKS = {"school": "для школьников", "spo": "для студентов колледжей"}
_FORMATS = {"online": "онлайн", "offline": "очно"}
_PERSON_FORMATS = {"online": "только онлайн", "offline": "только очно"}


def _grades(detail: Mapping[str, Any], person: Person) -> str:
    low, high = detail.get("min"), detail.get("max")
    unit = "класса" if person.track == "school" else "курса"
    if low is not None and high is not None:
        return f"она для {low}–{high} {unit}, а у тебя {person.grade}"
    if low is not None:
        return f"она с {low} {unit}, а у тебя {person.grade}"
    return f"она до {high} {unit}, а у тебя {person.grade}"


def _format(detail: Mapping[str, Any]) -> str:
    required, actual = detail["required"], detail["actual"]
    shown, chosen = _FORMATS.get(required, required), _PERSON_FORMATS.get(actual, actual)
    return f"она проходит {shown}, а в профиле выбран формат {chosen}"


_PHRASES: dict[str, Callable[[Mapping[str, Any], Person], str]] = {
    REQUIREMENT_REGION: lambda d, _: (
        f"она только для {'регионов' if len(d['regions']) > 1 else 'региона'} {', '.join(d['regions'])}, "
        f"а в профиле у тебя {d['actual']}"
    ),
    "track": lambda d, _: f"она {_TRACKS.get(d['required'], d['required'])}",
    REQUIREMENT_GRADE: _grades,
    "format": lambda d, _: _format(d),
    REQUIREMENT_MONEY: lambda d, _: f"она платная ({d['amount']} ₽), а в профиле платная подготовка не выбрана",
    REQUIREMENT_TIME: lambda d, _: f"ей нужно {d['hours_per_week']} ч в неделю, а у тебя {d['actual']}",
    REQUIREMENT_RESULT: lambda d, _: (
        f"ей нужен балл {d['min_score']} по предмету «{subject_name(d['subject'])}», а у тебя {d['actual']}"
    ),
}


def describe(problem: Unmet, person: Person) -> str:
    """One requirement the person does not meet, as a phrase about the opportunity: "она только для …"."""
    if problem.detail.get("problem") == "unreadable":
        return "её условия в каталоге записаны с ошибкой"
    phrase = _PHRASES.get(problem.type)
    return phrase(problem.detail, person) if phrase else "ты не подходишь под её условия"


def target_problems(target: OpportunityFacts, person: Person, *, today: date) -> list[str]:
    """Why the person cannot take the target, in phrases. Empty when nothing personal stands in the way."""
    if target.status != STATUS_PUBLISHED:
        return ["её сейчас нет в каталоге"]
    if target.due_on is not None and target.due_on < today:
        return [f"приём заявок закончился {target.due_on:%d.%m.%Y}"]
    problems: list[str] = []
    for problem in unmet_personal(target, person, capacity=person.hours_per_week):
        phrase = describe(problem, person)
        if problem.type == REQUIREMENT_REGION and movable(target):
            # Moving is the person's own answer in the profile: it is named as what can be changed.
            phrase += ", и переезд ты не рассматриваешь"
        problems.append(phrase)
    return problems
