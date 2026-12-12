"""Onboarding answers and the rules they must satisfy."""

from dataclasses import dataclass

from tnavigator.errors import InvalidInputError, NotFoundError
from tnavigator.modules.profile.domain.values import StudyFormat, Track

MIN_SCHOOL_GRADE = 1
MAX_SCHOOL_GRADE = 11
MIN_SPO_YEAR = 1
MAX_SPO_YEAR = 5
MIN_HOURS_PER_WEEK = 1
MAX_HOURS_PER_WEEK = 100
MAX_REGION_LENGTH = 128

# Changing these answers changes what a feasible plan looks like, so a change is reported as an event.
PLAN_RELEVANT_FIELDS = (
    "track", "grade", "region", "paid_prep", "paid_tuition", "prep_budget_monthly", "format", "ready_to_relocate",
)  # fmt: skip


class InvalidGradeError(InvalidInputError):
    code = "invalid_grade"
    detail = "Проверь класс или курс"


class InvalidHoursError(InvalidInputError):
    code = "invalid_hours_per_week"
    detail = f"Укажи от {MIN_HOURS_PER_WEEK} до {MAX_HOURS_PER_WEEK} часов в неделю"


class InvalidRegionError(InvalidInputError):
    code = "invalid_region"
    detail = "Укажи регион"


class InvalidBudgetError(InvalidInputError):
    code = "invalid_prep_budget"
    detail = "Бюджет на подготовку не может быть отрицательным"


class ProfileNotFoundError(NotFoundError):
    code = "profile_not_found"
    detail = "Анкета ещё не заполнена"


@dataclass(frozen=True, slots=True)
class OnboardingAnswers:
    track: Track
    grade: int
    region: str
    hours_per_week: int
    paid_prep: bool
    paid_tuition: bool
    prep_budget_monthly: int | None = None
    format: StudyFormat = StudyFormat.ANY
    ready_to_relocate: bool | None = None


def validated(answers: OnboardingAnswers) -> OnboardingAnswers:
    """Returns the answers in the form they are stored in, or raises the first violated rule."""
    low, high = (MIN_SCHOOL_GRADE, MAX_SCHOOL_GRADE) if answers.track is Track.SCHOOL else (MIN_SPO_YEAR, MAX_SPO_YEAR)
    if not low <= answers.grade <= high:
        raise InvalidGradeError
    if not MIN_HOURS_PER_WEEK <= answers.hours_per_week <= MAX_HOURS_PER_WEEK:
        raise InvalidHoursError
    region = " ".join(answers.region.split())
    if not region or len(region) > MAX_REGION_LENGTH:
        raise InvalidRegionError
    if answers.prep_budget_monthly is not None and answers.prep_budget_monthly < 0:
        raise InvalidBudgetError
    # A budget makes sense only for a person ready to pay for preparation.
    budget = answers.prep_budget_monthly if answers.paid_prep else None
    return OnboardingAnswers(
        track=answers.track,
        grade=answers.grade,
        region=region,
        hours_per_week=answers.hours_per_week,
        paid_prep=answers.paid_prep,
        paid_tuition=answers.paid_tuition,
        prep_budget_monthly=budget,
        format=answers.format,
        ready_to_relocate=answers.ready_to_relocate,
    )
