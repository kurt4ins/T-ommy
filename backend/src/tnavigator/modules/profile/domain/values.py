"""Closed lists of values used by the profile module."""

from enum import StrEnum

MIN_SKILL_LEVEL = 0
MAX_SKILL_LEVEL = 3  # 0 none, 1 beginner, 2 intermediate, 3 advanced


class Track(StrEnum):
    SCHOOL = "school"
    SPO = "spo"


class StudyFormat(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"
    ANY = "any"


class SkillSource(StrEnum):
    ACHIEVEMENT = "achievement"
    ANSWER = "answer"
    STEP = "step"
    FEEDBACK = "feedback"
    IMPORT = "import"


class AchievementResult(StrEnum):
    PARTICIPANT = "participant"  # участник
    PRIZE_WINNER = "prize_winner"  # призёр
    WINNER = "winner"  # победитель
    SCORE = "score"  # балл


class ExamScoreKind(StrEnum):
    TRIAL = "trial"  # пробный
    PREDICTED = "predicted"  # прогнозный
    FINAL = "final"  # итоговый


class Reaction(StrEnum):
    LIKE = "like"
    DISLIKE = "dislike"
