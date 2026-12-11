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


class AudienceTrack(StrEnum):
    """Who an opportunity is for. Stored in ``opportunities.audience_track``."""

    SCHOOL = "school"
    SPO = "spo"
    ANY = "any"


class OpportunityFormat(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"
    ANY = "any"


class ProgramLevel(StrEnum):
    BACHELOR = "bachelor"
    SPECIALIST = "specialist"


class SourceKind(StrEnum):
    """What a source page lists. Stored in ``sources.kind``."""

    PROGRAMS = "programs"  # university admission pages: loaded by hand for now, not crawled
    OLYMPIAD = "olympiad"
    COURSE = "course"
    INTERNSHIP = "internship"
    BENEFITS = "benefits"  # a university's document on what olympiad diplomas give at admission


CRAWLED_SOURCE_KINDS = (SourceKind.OLYMPIAD, SourceKind.COURSE, SourceKind.INTERNSHIP, SourceKind.BENEFITS)


class CrawlStatus(StrEnum):
    """Outcome of the last visit. Stored in ``sources.last_status``."""

    OK = "ok"
    UNCHANGED = "unchanged"
    QUARANTINED = "quarantined"  # at least one record failed the checks
    FETCH_FAILED = "fetch_failed"
    ROBOTS_DISALLOWED = "robots_disallowed"
    EXTRACTION_FAILED = "extraction_failed"


class Subject(StrEnum):
    """Exam subjects, shared by exam requirements and by outcomes that replace an exam score."""

    MATH = "math"
    INFORMATICS = "informatics"
    RUSSIAN = "russian"
    PHYSICS = "physics"
    ENGLISH = "english"
    CHEMISTRY = "chemistry"
    BIOLOGY = "biology"
    SOCIAL = "social"
    HISTORY = "history"
    LITERATURE = "literature"
    GEOGRAPHY = "geography"


SKILL_DOMAIN = "it"

# The closed list of skills the catalog may refer to: code -> name shown to people.
SKILL_VOCABULARY: dict[str, str] = {
    "programming": "Программирование",
    "python": "Python",
    "cpp": "C++",
    "java": "Java",
    "algorithms": "Алгоритмы и структуры данных",
    "olymp_informatics": "Олимпиадная информатика",
    "olymp_math": "Олимпиадная математика",
    "math": "Математика",
    "web": "Веб-разработка",
    "sql": "Базы данных и SQL",
    "git": "Git",
    "ml": "Машинное обучение",
    "data_analysis": "Анализ данных",
    "testing": "Тестирование",
    "devops": "DevOps",
    "english": "Английский язык",
}

MIN_SKILL_LEVEL = 0
MAX_SKILL_LEVEL = 3
