"""Exam scores: trial, predicted and final are kept apart, a forecast never replaces a fact."""

import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.profile.application import events
from tnavigator.modules.profile.domain import records as rules
from tnavigator.modules.profile.domain.entities import StoredExamScore
from tnavigator.modules.profile.domain.records import ExamScoreNotFoundError, UnknownSubjectError
from tnavigator.modules.profile.domain.values import ExamScoreKind
from tnavigator.modules.profile.infrastructure import repository
from tnavigator.modules.profile.infrastructure.models import ExamScoreModel

EVENT_EXAM_SCORE_CHANGED = "exam_score_changed"
# A university's own entrance test is stored next to EGE scores under this prefix; planning looks it up the same way.
INTERNAL_PREFIX = "internal:"
_SUBJECT_CODES = frozenset(subject.value for subject in catalog.Subject)


def known_subject(subject: str) -> str:
    """Scores are compared with program requirements by subject code, so only the catalog's codes are accepted."""
    subject = rules.clean_subject(subject)
    if subject.removeprefix(INTERNAL_PREFIX) not in _SUBJECT_CODES:
        raise UnknownSubjectError
    return subject


async def add_exam_score(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    subject: str,
    score: int,
    kind: ExamScoreKind,
    today: date,
    taken_on: date | None = None,
) -> StoredExamScore:
    """Trial scores accumulate. A subject has one final and one predicted score: a new one replaces it."""
    subject = known_subject(subject)
    rules.check_exam_score(score)
    if kind is not ExamScoreKind.PREDICTED:
        rules.check_not_future(taken_on, today)
    if kind is not ExamScoreKind.TRIAL:
        await repository.delete_exam_scores(session, user_id, subject=subject, kind=kind)
    row = ExamScoreModel(user_id=user_id, subject=subject, score=score, kind=kind.value, taken_on=taken_on)
    session.add(row)
    await session.flush()
    await events.report(
        session, EVENT_EXAM_SCORE_CHANGED, user_id, {"subject": subject, "kind": kind.value, "score": score}
    )
    return repository.to_stored_exam_score(row)


async def list_exam_scores(session: AsyncSession, user_id: uuid.UUID) -> list[StoredExamScore]:
    return [repository.to_stored_exam_score(row) for row in await repository.list_exam_score_rows(session, user_id)]


async def remove_exam_score(session: AsyncSession, user_id: uuid.UUID, score_id: uuid.UUID) -> None:
    if not await repository.delete_exam_scores(session, user_id, score_id=score_id):
        raise ExamScoreNotFoundError
