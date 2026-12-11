"""Rules of the profile that need no database."""

import uuid
from datetime import date

import pytest

from tnavigator.modules.profile.domain import onboarding, records, skills
from tnavigator.modules.profile.domain.onboarding import OnboardingAnswers
from tnavigator.modules.profile.domain.skills import SkillRecord
from tnavigator.modules.profile.domain.values import AchievementResult, SkillSource, StudyFormat, Track

STEP = uuid.UUID(int=1)


def answers(**changes: object) -> OnboardingAnswers:
    base: dict[str, object] = {
        "track": Track.SCHOOL,
        "grade": 10,
        "region": "Москва",
        "hours_per_week": 8,
        "paid_prep": False,
        "paid_tuition": False,
    }
    return OnboardingAnswers(**{**base, **changes})  # type: ignore[arg-type]


def test_valid_answers_are_kept_and_region_is_tidied() -> None:
    result = onboarding.validated(answers(region="  Республика   Татарстан "))

    assert result.region == "Республика Татарстан"
    assert result.format is StudyFormat.ANY


@pytest.mark.parametrize(("track", "grade"), [(Track.SCHOOL, 0), (Track.SCHOOL, 12), (Track.SPO, 0), (Track.SPO, 6)])
def test_grade_must_fit_the_track(track: Track, grade: int) -> None:
    with pytest.raises(onboarding.InvalidGradeError):
        onboarding.validated(answers(track=track, grade=grade))


@pytest.mark.parametrize("hours", [0, 101])
def test_hours_per_week_must_be_realistic(hours: int) -> None:
    with pytest.raises(onboarding.InvalidHoursError):
        onboarding.validated(answers(hours_per_week=hours))


def test_region_is_required() -> None:
    with pytest.raises(onboarding.InvalidRegionError):
        onboarding.validated(answers(region="   "))


def test_budget_cannot_be_negative() -> None:
    with pytest.raises(onboarding.InvalidBudgetError):
        onboarding.validated(answers(paid_prep=True, prep_budget_monthly=-1))


def test_budget_is_dropped_when_the_person_does_not_pay_for_preparation() -> None:
    assert onboarding.validated(answers(paid_prep=False, prep_budget_monthly=5000)).prep_budget_monthly is None
    assert onboarding.validated(answers(paid_prep=True, prep_budget_monthly=5000)).prep_budget_monthly == 5000


@pytest.mark.parametrize(
    ("condition", "result", "expected"),
    [
        (None, AchievementResult.PARTICIPANT, True),
        ("participation", AchievementResult.PARTICIPANT, True),
        ("prize_winner", AchievementResult.PARTICIPANT, False),
        ("prize_winner", AchievementResult.PRIZE_WINNER, True),
        ("prize_winner", AchievementResult.WINNER, True),
        ("winner", AchievementResult.PRIZE_WINNER, False),
        ("winner", AchievementResult.WINNER, True),
        ("something_new", AchievementResult.WINNER, False),
    ],
)
def test_outcome_condition_is_met_by_that_result_or_a_better_one(
    condition: str | None, result: AchievementResult, expected: bool
) -> None:
    assert skills.condition_met(condition, result) is expected


def test_evidence_raises_a_level_and_never_lowers_it() -> None:
    known = SkillRecord(level=2, source=SkillSource.ANSWER, source_ref=None)

    assert skills.gained(None, 1, SkillSource.STEP, "s") == SkillRecord(1, SkillSource.STEP, "s")
    assert skills.gained(known, 3, SkillSource.STEP, "s") == SkillRecord(3, SkillSource.STEP, "s")
    assert skills.gained(known, 2, SkillSource.STEP, "s") is None
    assert skills.gained(known, 1, SkillSource.STEP, "s") is None


def test_level_outside_the_scale_is_rejected() -> None:
    with pytest.raises(skills.InvalidSkillLevelError):
        skills.gained(None, 4, SkillSource.STEP, "s")
    with pytest.raises(skills.InvalidSkillLevelError):
        skills.answered(None, min_level=-1, has=True)


def test_yes_raises_the_level_to_the_asked_one() -> None:
    assert skills.answered(None, min_level=2, has=True) == SkillRecord(2, SkillSource.ANSWER, None)
    stronger = SkillRecord(3, SkillSource.ACHIEVEMENT, "a")
    assert skills.answered(stronger, min_level=2, has=True) is None


def test_no_makes_an_unknown_skill_a_known_zero() -> None:
    assert skills.answered(None, min_level=2, has=False) == SkillRecord(0, SkillSource.ANSWER, None)


def test_no_caps_a_derived_level_just_below_the_asked_one() -> None:
    derived = SkillRecord(3, SkillSource.ACHIEVEMENT, "a")

    assert skills.answered(derived, min_level=2, has=False) == SkillRecord(1, SkillSource.ANSWER, None)
    assert skills.answered(SkillRecord(1, SkillSource.STEP, "s"), min_level=2, has=False) is None


@pytest.mark.parametrize(
    ("feedback", "actual", "planned", "delta"),
    [
        ("easy", None, None, 1),
        ("hard", None, None, -1),
        ("ok", None, None, 0),
        ("ok", 10, 10, 0),
        ("ok", 15, 10, -1),
        ("ok", 5, 10, 1),
        ("ok", 5, 0, 0),
        ("easy", 30, 10, 1),
    ],
)
def test_feedback_moves_the_level_by_one_notch(
    feedback: str, actual: int | None, planned: int | None, delta: int
) -> None:
    assert skills.feedback_delta(feedback, actual_hours=actual, planned_hours=planned) == delta


def test_unknown_feedback_is_rejected() -> None:
    with pytest.raises(skills.InvalidFeedbackError):
        skills.feedback_delta("so-so")


def test_feedback_adjusts_only_what_the_step_gave() -> None:
    from_step = SkillRecord(2, SkillSource.STEP, str(STEP))
    from_elsewhere = SkillRecord(2, SkillSource.ACHIEVEMENT, "a")

    assert skills.adjusted(from_step, STEP, -1) == SkillRecord(1, SkillSource.FEEDBACK, f"{STEP}:2")
    assert skills.adjusted(from_step, STEP, 1) == SkillRecord(3, SkillSource.FEEDBACK, f"{STEP}:2")
    assert skills.adjusted(from_elsewhere, STEP, -1) is None
    assert skills.adjusted(from_step, uuid.UUID(int=2), -1) is None


def test_changing_feedback_starts_from_the_level_the_step_gave() -> None:
    after_hard = skills.adjusted(SkillRecord(2, SkillSource.STEP, str(STEP)), STEP, -1)
    assert after_hard is not None

    assert skills.adjusted(after_hard, STEP, -1) == after_hard
    assert skills.adjusted(after_hard, STEP, 1) == SkillRecord(3, SkillSource.FEEDBACK, f"{STEP}:2")
    assert skills.adjusted(after_hard, STEP, 0) == SkillRecord(2, SkillSource.STEP, str(STEP))


def test_adjusted_level_stays_on_the_scale() -> None:
    top = skills.adjusted(SkillRecord(3, SkillSource.STEP, str(STEP)), STEP, 1)
    bottom = skills.adjusted(SkillRecord(0, SkillSource.STEP, str(STEP)), STEP, -1)

    assert top is not None
    assert top.level == 3
    assert bottom is not None
    assert bottom.level == 0


def test_score_is_not_offered_as_an_achievement_result() -> None:
    with pytest.raises(records.AchievementResultNotOfferedError):
        records.check_selectable_result(AchievementResult.SCORE)
    assert records.check_selectable_result(AchievementResult.WINNER) is AchievementResult.WINNER


def test_manual_title_is_tidied_and_required() -> None:
    assert records.clean_title("  Школьный   хакатон ") == "Школьный хакатон"
    for bad in (None, "", "   ", "x" * 501):
        with pytest.raises(records.InvalidAchievementError):
            records.clean_title(bad)


def test_link_must_be_a_web_address() -> None:
    assert records.clean_link(None) is None
    assert records.clean_link("  ") is None
    assert records.clean_link(" https://example.com/diploma ") == "https://example.com/diploma"
    with pytest.raises(records.InvalidLinkError):
        records.clean_link("javascript:alert(1)")


def test_dates_cannot_be_in_the_future() -> None:
    today = date(2026, 12, 11)

    assert records.check_not_future(today, today) == today
    assert records.check_not_future(None, today) is None
    with pytest.raises(records.DateInFutureError):
        records.check_not_future(date(2026, 12, 12), today)


def test_subject_is_stored_in_one_form() -> None:
    assert records.clean_subject("  Математика  ") == "математика"
    assert records.clean_subject("internal:Математика") == "internal:математика"
    with pytest.raises(records.InvalidSubjectError):
        records.clean_subject(" ")


@pytest.mark.parametrize("score", [-1, 101])
def test_exam_score_must_be_between_0_and_100(score: int) -> None:
    with pytest.raises(records.InvalidExamScoreError):
        records.check_exam_score(score)
