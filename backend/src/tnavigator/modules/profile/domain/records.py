"""Achievements, exam scores and feed reactions: rules of what a person may add to the profile."""

from datetime import date

from tnavigator.errors import InvalidInputError, NotFoundError
from tnavigator.modules.profile.domain.values import AchievementResult

MAX_TITLE_LENGTH = 500
MAX_LINK_LENGTH = 2000
MAX_SUBJECT_LENGTH = 64
MIN_EXAM_SCORE = 0
MAX_EXAM_SCORE = 100

# The schema has no column for the number behind "score", so a person cannot pick it:
# numeric results live in exam scores (decision 12 in the decision log).
SELECTABLE_RESULTS = (AchievementResult.PARTICIPANT, AchievementResult.PRIZE_WINNER, AchievementResult.WINNER)


class InvalidAchievementError(InvalidInputError):
    code = "invalid_achievement"
    detail = "Выбери достижение из каталога или впиши название"


class AchievementResultNotOfferedError(InvalidInputError):
    code = "achievement_result_not_offered"
    detail = "Выбери результат: участник, призёр или победитель. Баллы экзаменов добавляются отдельно"


class InvalidLinkError(InvalidInputError):
    code = "invalid_link"
    detail = "Ссылка должна начинаться с http:// или https://"


class DateInFutureError(InvalidInputError):
    code = "date_in_future"
    detail = "Дата не может быть в будущем"


class InvalidExamScoreError(InvalidInputError):
    code = "invalid_exam_score"
    detail = f"Балл должен быть от {MIN_EXAM_SCORE} до {MAX_EXAM_SCORE}"


class InvalidSubjectError(InvalidInputError):
    code = "invalid_subject"
    detail = "Укажи предмет"


class UnknownSubjectError(InvalidInputError):
    code = "unknown_subject"
    detail = "Такого предмета нет в списке. Выбери предмет из предложенных"


class AchievementNotFoundError(NotFoundError):
    code = "achievement_not_found"
    detail = "Достижение не найдено"


class ExamScoreNotFoundError(NotFoundError):
    code = "exam_score_not_found"
    detail = "Балл не найден"


class OpportunityNotFoundError(NotFoundError):
    code = "opportunity_not_found"
    detail = "Такой возможности нет в каталоге"


def check_selectable_result(result: AchievementResult) -> AchievementResult:
    if result not in SELECTABLE_RESULTS:
        raise AchievementResultNotOfferedError
    return result


def clean_title(title: str | None) -> str:
    cleaned = " ".join((title or "").split())
    if not cleaned or len(cleaned) > MAX_TITLE_LENGTH:
        raise InvalidAchievementError
    return cleaned


def clean_link(link: str | None) -> str | None:
    if link is None or not link.strip():
        return None
    cleaned = link.strip()
    if len(cleaned) > MAX_LINK_LENGTH or not cleaned.startswith(("http://", "https://")):
        raise InvalidLinkError
    return cleaned


def check_not_future(day: date | None, today: date) -> date | None:
    if day is not None and day > today:
        raise DateInFutureError
    return day


def clean_subject(subject: str) -> str:
    """Subjects are compared case-insensitively, so they are stored in one form."""
    cleaned = " ".join(subject.split()).lower()
    if not cleaned or len(cleaned) > MAX_SUBJECT_LENGTH:
        raise InvalidSubjectError
    return cleaned


def check_exam_score(score: int) -> int:
    if not MIN_EXAM_SCORE <= score <= MAX_EXAM_SCORE:
        raise InvalidExamScoreError
    return score
