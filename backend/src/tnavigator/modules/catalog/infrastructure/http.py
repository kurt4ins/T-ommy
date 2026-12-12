"""HTTP endpoints of the catalog module."""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated

from litestar import Controller, get, post
from litestar.params import FromPath, FromQuery, QueryParameter
from litestar.status_codes import HTTP_204_NO_CONTENT

from tnavigator.modules.accounts.interface import AuthRequest, require_staff
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.catalog.application import review
from tnavigator.modules.catalog.domain.entities import (
    AdmissionStat,
    ExamRequirement,
    Opportunity,
    OpportunityFilter,
    OpportunityNotFoundError,
    Organization,
    Program,
    ProgramNotFoundError,
    QuarantinedVersion,
)
from tnavigator.modules.catalog.domain.values import AudienceTrack, OpportunityFormat, OpportunityKind
from tnavigator.modules.profile import interface as profile
from tnavigator.web import DbSession

Limit = Annotated[int, QueryParameter(ge=1, le=200)]


@dataclass(frozen=True, slots=True)
class ProgramDetails:
    program: Program
    admission_stats: list[AdmissionStat]
    """Passing scores by year, newest first, budget and paid separately."""
    exam_requirements: list[ExamRequirement]
    """Rows sharing ``choice_group`` are alternatives: one subject of the group is taken."""


class CatalogController(Controller):
    path = "/api/catalog"
    tags = ("catalog",)

    @get("/opportunities", exclude_from_auth=True, summary="Search published opportunities")
    async def search_opportunities(  # noqa: PLR0917 - query parameters
        self,
        db_session: DbSession,
        kind: FromQuery[list[OpportunityKind] | None] = None,
        track: FromQuery[AudienceTrack | None] = None,
        grade: Annotated[int | None, QueryParameter(ge=1, le=11)] = None,
        max_price: Annotated[int | None, QueryParameter(ge=0)] = None,
        format: FromQuery[OpportunityFormat | None] = None,  # noqa: A002 - the name of the query parameter
        deadline_from: FromQuery[date | None] = None,
        text: FromQuery[str | None] = None,
        limit: Limit = 50,
    ) -> list[Opportunity]:
        filter_ = OpportunityFilter(
            kinds=kind or (),
            track=track,
            grade=grade,
            max_price=max_price,
            format=format,
            deadline_from=deadline_from,
            text=text,
        )
        return await catalog.search_opportunities(db_session, filter_, limit=limit)

    @get("/opportunities/{opportunity_id:uuid}", exclude_from_auth=True, summary="One opportunity")
    async def get_opportunity(self, opportunity_id: FromPath[uuid.UUID], db_session: DbSession) -> Opportunity:
        found = await catalog.get_opportunities(db_session, [opportunity_id])
        if not found:
            raise OpportunityNotFoundError
        return found[0]

    @get("/feed", summary="Feed of opportunities for the current person, without those already reacted to")
    async def feed(self, request: AuthRequest, db_session: DbSession, limit: Limit = 20) -> list[Opportunity]:
        answers = await profile.get_profile(db_session, request.user.id)
        reactions = await profile.get_feed_reactions(db_session, request.user.id)
        return await catalog.get_feed(
            db_session,
            track=answers.track if answers else None,
            grade=answers.grade if answers and answers.track == profile.Track.SCHOOL else None,
            free_only=bool(answers and not answers.paid_prep),
            format=answers.format if answers else None,
            # A person ready to move sees what other regions offer as well.
            region=answers.region if answers and not answers.ready_to_relocate else None,
            exclude_ids=list(reactions),
            limit=limit,
        )

    @get("/programs", exclude_from_auth=True, summary="Search university programs")
    async def search_programs(
        self,
        db_session: DbSession,
        text: FromQuery[str | None] = None,
        organization_id: FromQuery[uuid.UUID | None] = None,
        limit: Limit = 50,
    ) -> list[Program]:
        return await catalog.search_programs(db_session, text=text, organization_id=organization_id, limit=limit)

    @get(
        "/programs/{program_id:uuid}",
        exclude_from_auth=True,
        summary="A program with passing scores and exam requirements",
    )
    async def get_program(self, program_id: FromPath[uuid.UUID], db_session: DbSession) -> ProgramDetails:
        found = await catalog.get_programs(db_session, [program_id])
        if not found:
            raise ProgramNotFoundError
        return ProgramDetails(
            program=found[0],
            admission_stats=await catalog.get_admission_stats(db_session, program_id),
            exam_requirements=await catalog.get_exam_requirements(db_session, program_id),
        )

    @get("/organizations", exclude_from_auth=True, summary="Find organizations by name or colloquial name")
    async def find_organizations(self, db_session: DbSession, name: FromQuery[str]) -> list[Organization]:
        return await catalog.find_organizations(db_session, name)


class CatalogStaffController(Controller):
    """The short list for the team: extractions that failed the automatic checks."""

    path = "/api/catalog/staff"
    tags = ("catalog-staff",)
    guards = (require_staff,)

    @get("/quarantine", summary="Extractions waiting for a decision, newest first")
    async def quarantine(self, db_session: DbSession, limit: Limit = 100) -> list[QuarantinedVersion]:
        return await review.list_quarantined(db_session, limit=limit)

    @post(
        "/quarantine/{version_id:uuid}/accept",
        status_code=HTTP_204_NO_CONTENT,
        summary="Publish the extraction as it is",
    )
    async def accept(self, version_id: FromPath[uuid.UUID], request: AuthRequest, db_session: DbSession) -> None:
        await review.accept(db_session, version_id, staff_user_id=request.user.id, now=datetime.now(UTC))

    @post(
        "/quarantine/{version_id:uuid}/reject",
        status_code=HTTP_204_NO_CONTENT,
        summary="Discard the extraction, keep what is published",
    )
    async def reject(self, version_id: FromPath[uuid.UUID], request: AuthRequest, db_session: DbSession) -> None:
        await review.reject(db_session, version_id, staff_user_id=request.user.id, now=datetime.now(UTC))
