"""Preparing for an exam on one's own: a step of the plan that no catalog record stands behind.

Every program asks for exams, but the catalog does not have a course for every subject. Such a
subject still gets a step, so that the person sees it in the plan and so that one step serving
programs of several universities shows as a shared node. Nothing is made up about it: the hours
are unknown and are reported as unknown, and a catalog course for the same subject is preferred.

In the planning rules the step looks like any other opportunity. In the database it is stored
with no ``opportunity_id`` and is recognised by its kind and title.
"""

import uuid
from collections.abc import Iterable

from tnavigator.modules.planning.domain.facts import OUTCOME_SKILL, OpportunityFacts, OutcomeFacts, ProgramFacts

OWN_PREP_KIND = "exam_prep"

_NAMESPACE = uuid.UUID("6f0f5d0e-3c56-4d0b-9f43-6b1a8f8f2a11")
_NOBODY = uuid.UUID(int=0)

_SUBJECT_NAMES = {
    "math": "математика",
    "informatics": "информатика",
    "russian": "русский язык",
    "physics": "физика",
    "english": "английский язык",
    "chemistry": "химия",
    "biology": "биология",
    "social": "обществознание",
    "history": "история",
    "literature": "литература",
    "geography": "география",
}


def subject_name(subject: str) -> str:
    """The school subject in words, or its code when it has no name here."""
    return _SUBJECT_NAMES.get(subject, subject)


def own_prep_title(subject: str) -> str:
    return f"Подготовка к экзамену: {subject_name(subject)}"


def own_prep_id(title: str) -> uuid.UUID:
    """The id the planning rules know the step by. It is derived from the title, so it is the same every time."""
    return uuid.uuid5(_NAMESPACE, title)


def planning_opportunity_id(opportunity_id: uuid.UUID | None, kind: str, title: str) -> uuid.UUID | None:
    """What a stored step is called in the planning rules: its catalog record, or the id of its own preparation."""
    if opportunity_id is None and kind == OWN_PREP_KIND:
        return own_prep_id(title)
    return opportunity_id


def stored_opportunity_id(opportunity_id: uuid.UUID | None, kind: str) -> uuid.UUID | None:
    """The catalog record to store with a step: own preparation has none."""
    return None if kind == OWN_PREP_KIND else opportunity_id


def own_preparation(subject: str) -> OpportunityFacts:
    title = own_prep_title(subject)
    return OpportunityFacts(
        id=own_prep_id(title),
        organization_id=_NOBODY,
        kind=OWN_PREP_KIND,
        title=title,
        price=0,
        outcomes=(OutcomeFacts(id=uuid.uuid5(_NAMESPACE, f"outcome:{title}"), type=OUTCOME_SKILL, subject=subject),),
    )


def own_preparations(programs: Iterable[ProgramFacts]) -> tuple[OpportunityFacts, ...]:
    """One step of own preparation for every exam subject the programs ask for."""
    subjects = sorted({rule.subject for program in programs for rule in program.current_rules()[1]})
    return tuple(own_preparation(subject) for subject in subjects)
