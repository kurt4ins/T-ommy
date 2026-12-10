"""Closed lists of values used by the catalog module."""

from enum import StrEnum


class OrganizationKind(StrEnum):
    UNIVERSITY = "university"
    EMPLOYER = "employer"
    PLATFORM = "platform"
    OLYMPIAD_ORG = "olympiad_org"


class Funding(StrEnum):
    BUDGET = "budget"
    PAID = "paid"


class ExamKind(StrEnum):
    EGE = "ege"
    INTERNAL = "internal"  # the university's own entrance test


class OpportunityKind(StrEnum):
    OLYMPIAD = "olympiad"
    COURSE = "course"
    INTERNSHIP = "internship"
    EXAM = "exam"
    EVENT = "event"


class OpportunityStatus(StrEnum):
    PUBLISHED = "published"
    PENDING = "pending"
    ARCHIVED = "archived"


class RequirementType(StrEnum):
    GRADE = "grade"
    REGION = "region"
    SKILL = "skill"
    RESULT = "result"
    TIME = "time"
    MONEY = "money"


class OutcomeType(StrEnum):
    ADMISSION_WITHOUT_EXAMS = "admission_without_exams"
    EXAM_100 = "exam_100"
    EXTRA_POINTS = "extra_points"
    SKILL = "skill"
    CERTIFICATE = "certificate"
    PORTFOLIO = "portfolio"
    NEXT_STAGE = "next_stage"


class OutcomeCondition(StrEnum):
    PARTICIPATION = "participation"  # участие
    PRIZE_WINNER = "prize_winner"  # призёр
    WINNER = "winner"  # победитель


class VersionStatus(StrEnum):
    AUTO_PUBLISHED = "auto_published"
    QUARANTINED = "quarantined"
    REJECTED = "rejected"
