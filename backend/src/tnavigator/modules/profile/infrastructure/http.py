"""HTTP endpoints of the profile module."""

import uuid
from datetime import UTC, date, datetime
from typing import Annotated

import msgspec
from litestar import Controller, delete, get, patch, post, put
from litestar.params import Body, FromPath
from litestar.status_codes import HTTP_200_OK, HTTP_201_CREATED

from tnavigator.modules.accounts.interface import AuthRequest
from tnavigator.modules.profile.application import achievements, exam_scores, onboarding, reactions, skills
from tnavigator.modules.profile.domain.entities import AchievementDetails, Profile, StoredExamScore, UserSkill
from tnavigator.modules.profile.domain.onboarding import OnboardingAnswers, ProfileNotFoundError
from tnavigator.modules.profile.domain.values import (
    AchievementResult,
    ExamScoreKind,
    Reaction,
    SkillSource,
    StudyFormat,
    Track,
)
from tnavigator.modules.profile.infrastructure import repository
from tnavigator.web import DbSession


class ProfileRequest(msgspec.Struct):
    """Onboarding answers."""

    track: Track
    grade: int
    """School grade or SPO year."""
    region: str
    hours_per_week: int
    paid_prep: bool
    """Ready to pay for courses."""
    paid_tuition: bool
    """Considers paid tuition."""
    prep_budget_monthly: int | None = None
    format: StudyFormat = StudyFormat.ANY
    ready_to_relocate: bool | None = None
    """Ready to study or work in another city. ``null``: not answered yet."""


class ProfilePatchRequest(msgspec.Struct, omit_defaults=True):
    """Only the fields present in the body change."""

    track: Track | msgspec.UnsetType = msgspec.UNSET
    grade: int | msgspec.UnsetType = msgspec.UNSET
    region: str | msgspec.UnsetType = msgspec.UNSET
    hours_per_week: int | msgspec.UnsetType = msgspec.UNSET
    paid_prep: bool | msgspec.UnsetType = msgspec.UNSET
    paid_tuition: bool | msgspec.UnsetType = msgspec.UNSET
    prep_budget_monthly: int | msgspec.UnsetType | None = msgspec.UNSET
    format: StudyFormat | msgspec.UnsetType = msgspec.UNSET
    ready_to_relocate: bool | msgspec.UnsetType | None = msgspec.UNSET


class ProfileResponse(msgspec.Struct):
    track: Track
    grade: int
    region: str
    hours_per_week: int
    paid_prep: bool
    paid_tuition: bool
    prep_budget_monthly: int | None
    format: StudyFormat
    ready_to_relocate: bool | None


class SkillResponse(msgspec.Struct):
    code: str
    name: str
    domain: str
    level: int
    """0 none, 1 beginner, 2 intermediate, 3 advanced."""
    source: SkillSource


class SkillAnswerRequest(msgspec.Struct):
    """Answer to "can you do this at this level?"."""

    skill_code: str
    min_level: int
    answer: bool


class AchievementRequest(msgspec.Struct):
    """Give ``opportunity_id`` to pick from the catalog, or ``title`` to add an achievement by hand."""

    result: AchievementResult
    opportunity_id: uuid.UUID | None = None
    title: str | None = None
    obtained_on: date | None = None
    link: str | None = None


class BenefitResponse(msgspec.Struct):
    type: str
    program_id: uuid.UUID | None
    subject: str | None
    points: int | None
    confirm_min_score: int | None
    """The benefit works only with an exam score not lower than this."""


class AchievementResponse(msgspec.Struct):
    id: uuid.UUID
    title: str
    result: AchievementResult
    opportunity_id: uuid.UUID | None
    step_id: uuid.UUID | None
    """Set when the achievement came from a finished step of the plan. Such achievements cannot be removed."""
    obtained_on: date | None
    link: str | None
    benefits: list[BenefitResponse]


class ExamScoreRequest(msgspec.Struct):
    subject: str
    score: int
    kind: ExamScoreKind
    taken_on: date | None = None


class ExamScoreResponse(msgspec.Struct):
    id: uuid.UUID
    subject: str
    score: int
    kind: ExamScoreKind
    taken_on: date | None


class ReactionRequest(msgspec.Struct):
    reaction: Reaction


class ReactionResponse(msgspec.Struct):
    opportunity_id: uuid.UUID
    reaction: Reaction


def _today() -> date:
    return datetime.now(UTC).date()


def _profile_response(profile: Profile) -> ProfileResponse:
    return ProfileResponse(
        track=profile.track,
        grade=profile.grade,
        region=profile.region,
        hours_per_week=profile.hours_per_week,
        paid_prep=profile.paid_prep,
        paid_tuition=profile.paid_tuition,
        prep_budget_monthly=profile.prep_budget_monthly,
        format=profile.format,
        ready_to_relocate=profile.ready_to_relocate,
    )


def _skill_response(skill: UserSkill) -> SkillResponse:
    return SkillResponse(code=skill.code, name=skill.name, domain=skill.domain, level=skill.level, source=skill.source)


def _achievement_response(details: AchievementDetails) -> AchievementResponse:
    achievement = details.achievement
    return AchievementResponse(
        id=achievement.id,
        title=achievement.title,
        result=achievement.result,
        opportunity_id=achievement.opportunity_id,
        step_id=achievement.step_id,
        obtained_on=achievement.obtained_on,
        link=details.link,
        benefits=[
            BenefitResponse(
                type=benefit.type,
                program_id=benefit.program_id,
                subject=benefit.subject,
                points=benefit.points,
                confirm_min_score=benefit.confirm_min_score,
            )
            for benefit in details.benefits
        ],
    )


def _exam_score_response(score: StoredExamScore) -> ExamScoreResponse:
    return ExamScoreResponse(
        id=score.id, subject=score.subject, score=score.score, kind=score.kind, taken_on=score.taken_on
    )


class ProfileController(Controller):
    path = "/api/profile"
    tags = ("profile",)

    @get("/", summary="Onboarding answers of the current user")
    async def read(self, request: AuthRequest, db_session: DbSession) -> ProfileResponse:
        row = await repository.get_profile_row(db_session, request.user.id)
        if row is None:
            raise ProfileNotFoundError
        return _profile_response(repository.to_profile(row))

    @put("/", summary="Save onboarding answers (right after registration) or replace them")
    async def save(
        self, request: AuthRequest, data: Annotated[ProfileRequest, Body()], db_session: DbSession
    ) -> ProfileResponse:
        answers = OnboardingAnswers(
            track=data.track,
            grade=data.grade,
            region=data.region,
            hours_per_week=data.hours_per_week,
            paid_prep=data.paid_prep,
            paid_tuition=data.paid_tuition,
            prep_budget_monthly=data.prep_budget_monthly,
            format=data.format,
            ready_to_relocate=data.ready_to_relocate,
        )
        return _profile_response(await onboarding.save_answers(db_session, request.user.id, answers))

    @patch("/", summary="Change some of the onboarding answers")
    async def edit(
        self, request: AuthRequest, data: Annotated[ProfilePatchRequest, Body()], db_session: DbSession
    ) -> ProfileResponse:
        changes = {name: value for name, value in msgspec.structs.asdict(data).items() if value is not msgspec.UNSET}
        return _profile_response(await onboarding.edit_answers(db_session, request.user.id, changes))

    @get("/skills", summary="Known skill levels. A skill missing from the list is unknown and counts as zero")
    async def list_skills(self, request: AuthRequest, db_session: DbSession) -> list[SkillResponse]:
        return [_skill_response(skill) for skill in await repository.list_user_skills(db_session, request.user.id)]

    @post("/skills/answers", status_code=HTTP_200_OK, summary="Answer yes or no to a requirement of the route")
    async def answer_skill(
        self, request: AuthRequest, data: Annotated[SkillAnswerRequest, Body()], db_session: DbSession
    ) -> SkillResponse:
        skill = await skills.answer_skill_question(
            db_session, request.user.id, skill_code=data.skill_code, min_level=data.min_level, has=data.answer
        )
        return _skill_response(skill)

    @get("/achievements", summary="Achievements with the benefits they give")
    async def list_achievements(self, request: AuthRequest, db_session: DbSession) -> list[AchievementResponse]:
        details = await achievements.list_achievements(db_session, request.user.id)
        return [_achievement_response(item) for item in details]

    @post("/achievements", status_code=HTTP_201_CREATED, summary="Add an achievement from the catalog or by hand")
    async def add_achievement(
        self, request: AuthRequest, data: Annotated[AchievementRequest, Body()], db_session: DbSession
    ) -> AchievementResponse:
        details = await achievements.add_achievement(
            db_session,
            request.user.id,
            result=data.result,
            today=_today(),
            opportunity_id=data.opportunity_id,
            title=data.title,
            obtained_on=data.obtained_on,
            link=data.link,
        )
        return _achievement_response(details)

    @delete("/achievements/{achievement_id:uuid}", summary="Remove an achievement added by the person")
    async def remove_achievement(
        self, request: AuthRequest, achievement_id: FromPath[uuid.UUID], db_session: DbSession
    ) -> None:
        await achievements.remove_achievement(db_session, request.user.id, achievement_id)

    @get("/exam-scores", summary="Exam scores: trial, predicted and final separately")
    async def list_exam_scores(self, request: AuthRequest, db_session: DbSession) -> list[ExamScoreResponse]:
        scores = await exam_scores.list_exam_scores(db_session, request.user.id)
        return [_exam_score_response(score) for score in scores]

    @post("/exam-scores", status_code=HTTP_201_CREATED, summary="Add an exam score")
    async def add_exam_score(
        self, request: AuthRequest, data: Annotated[ExamScoreRequest, Body()], db_session: DbSession
    ) -> ExamScoreResponse:
        score = await exam_scores.add_exam_score(
            db_session,
            request.user.id,
            subject=data.subject,
            score=data.score,
            kind=data.kind,
            today=_today(),
            taken_on=data.taken_on,
        )
        return _exam_score_response(score)

    @delete("/exam-scores/{score_id:uuid}", summary="Remove an exam score")
    async def remove_exam_score(
        self, request: AuthRequest, score_id: FromPath[uuid.UUID], db_session: DbSession
    ) -> None:
        await exam_scores.remove_exam_score(db_session, request.user.id, score_id)

    @get("/reactions", summary="Reactions of the person in the feed")
    async def list_reactions(self, request: AuthRequest, db_session: DbSession) -> list[ReactionResponse]:
        found = await repository.get_feed_reactions(db_session, request.user.id)
        return [ReactionResponse(opportunity_id=key, reaction=value) for key, value in found.items()]

    @put("/reactions/{opportunity_id:uuid}", summary="Mark an opportunity as interesting or not")
    async def react(
        self,
        request: AuthRequest,
        opportunity_id: FromPath[uuid.UUID],
        data: Annotated[ReactionRequest, Body()],
        db_session: DbSession,
    ) -> ReactionResponse:
        await reactions.react(db_session, request.user.id, opportunity_id, data.reaction)
        return ReactionResponse(opportunity_id=opportunity_id, reaction=data.reaction)

    @delete("/reactions/{opportunity_id:uuid}", summary="Withdraw a reaction")
    async def withdraw_reaction(
        self, request: AuthRequest, opportunity_id: FromPath[uuid.UUID], db_session: DbSession
    ) -> None:
        await reactions.withdraw(db_session, request.user.id, opportunity_id)
