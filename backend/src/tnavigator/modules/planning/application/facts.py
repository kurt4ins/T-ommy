"""Copies catalog and profile objects into the plain facts the planning rules work with."""

from collections.abc import Mapping, Sequence

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning.domain.facts import (
    AchievementFact,
    ExamRule,
    OpportunityFacts,
    OutcomeFacts,
    PassingScore,
    Person,
    ProgramFacts,
    RequirementFacts,
    Score,
)
from tnavigator.modules.profile import interface as profile


def program_facts(
    program: catalog.Program,
    stats: Sequence[catalog.AdmissionStat] = (),
    requirements: Sequence[catalog.ExamRequirement] = (),
) -> ProgramFacts:
    return ProgramFacts(
        id=program.id,
        organization_id=program.organization_id,
        name=program.name,
        max_total_score=program.max_total_score,
        exam_rules=tuple(
            ExamRule(r.year, r.subject, r.exam_kind.value, r.min_score, r.choice_group) for r in requirements
        ),
        passing_scores=tuple(PassingScore(s.year, s.funding.value, s.passing_score) for s in stats),
    )


def opportunity_facts(opportunity: catalog.Opportunity) -> OpportunityFacts:
    return OpportunityFacts(
        id=opportunity.id,
        organization_id=opportunity.organization_id,
        kind=opportunity.kind.value,
        title=opportunity.title,
        status=opportunity.status.value,
        is_stale=opportunity.is_stale,
        # The catalog writes "any" for an opportunity open to everybody: that is no restriction at all.
        audience_track=None if opportunity.audience_track == catalog.AudienceTrack.ANY else opportunity.audience_track,
        grade_min=opportunity.grade_min,
        grade_max=opportunity.grade_max,
        format=opportunity.format,
        price=opportunity.price,
        hours_total=opportunity.hours_total,
        hours_per_week=opportunity.hours_per_week,
        starts_on=opportunity.starts_on,
        deadline_on=opportunity.deadline_on,
        ends_on=opportunity.ends_on,
        requirements=tuple(
            RequirementFacts(r.type.value, r.skill_code, r.min_level, r.value) for r in opportunity.requirements
        ),
        outcomes=tuple(
            OutcomeFacts(
                id=o.id,
                type=o.type.value,
                condition=o.condition.value if o.condition else None,
                confirm_min_score=o.confirm_min_score,
                skill_code=o.skill_code,
                level=o.level,
                program_id=o.program_id,
                subject=o.subject,
                points=o.points,
                next_opportunity_id=o.next_opportunity_id,
            )
            for o in opportunity.outcomes
        ),
    )


def person_facts(
    answers: profile.Profile,
    *,
    skill_levels: Mapping[str, int],
    scores: Sequence[profile.ExamScore],
    achievements: Sequence[profile.Achievement],
) -> Person:
    return Person(
        track=answers.track.value,
        grade=answers.grade,
        region=answers.region,
        hours_per_week=answers.hours_per_week,
        paid_prep=answers.paid_prep,
        paid_tuition=answers.paid_tuition,
        prep_budget_monthly=answers.prep_budget_monthly,
        format=answers.format.value,
        ready_to_relocate=bool(answers.ready_to_relocate),
        skill_levels=dict(skill_levels),
        scores=tuple(Score(s.subject, s.score, s.kind.value, s.taken_on) for s in scores),
        achievements=tuple(
            AchievementFact(a.opportunity_id, a.result.value) for a in achievements if a.opportunity_id is not None
        ),
    )
