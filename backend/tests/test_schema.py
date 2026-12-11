"""The migrations build exactly the agreed schema, and its key rules hold in the database."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from scripts import export_schema_docs
from tests.conftest import run_alembic
from tnavigator.models import Base, accompaniment, accounts, catalog, planning, profile

EXPECTED_TABLES = {
    # accounts
    "users", "telegram_links", "telegram_link_codes",
    # profile
    "profiles", "skills", "user_skills", "achievements", "exam_scores", "feed_reactions",
    # catalog
    "organizations", "sources", "programs", "program_admission_stats", "program_exam_requirements",
    "opportunities", "opportunity_requirements", "opportunity_outcomes", "opportunity_versions",
    # planning
    "goals", "goal_variants", "plans", "plan_versions", "steps", "plan_version_steps", "step_edges",
    "step_variant_links",
    # agent
    "agent_runs", "agent_run_steps", "chat_messages",
    # accompaniment
    "events", "event_impacts", "notifications", "notification_settings", "outbox",
}  # fmt: skip


async def test_migrations_create_the_34_agreed_tables(db_session: AsyncSession) -> None:
    rows = await db_session.scalars(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    )

    assert len(EXPECTED_TABLES) == 34
    assert set(rows) - {"alembic_version"} == EXPECTED_TABLES
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_models_and_migrations_do_not_drift() -> None:
    """Fails when a model was changed without a migration."""
    result = run_alembic("check")

    assert result.returncode == 0, result.stdout + result.stderr


async def test_every_table_has_uuid_id_and_created_at(db_session: AsyncSession) -> None:
    rows = await db_session.execute(
        text(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'public' AND column_name IN ('id', 'created_at')"
        )
    )
    columns = {(table, column): data_type for table, column, data_type in rows}

    for table in EXPECTED_TABLES:
        assert columns[table, "id"] == "uuid", table
        assert columns[table, "created_at"] == "timestamp with time zone", table


async def _user(session: AsyncSession) -> uuid.UUID:
    now = datetime.now(UTC)
    user_id = uuid.uuid4()
    await session.execute(
        insert(accounts.UserModel).values(
            id=user_id,
            email=f"{user_id}@example.com",
            password_hash="x",
            age_confirmed_at=now,
            consent_at=now,
            calendar_token=str(user_id),
        )
    )
    return user_id


async def _goal(session: AsyncSession, user_id: uuid.UUID, status: str = "active") -> uuid.UUID:
    goal_id = uuid.uuid4()
    await session.execute(
        insert(planning.GoalModel).values(id=goal_id, user_id=user_id, type="university", title="ИТМО", status=status)
    )
    return goal_id


async def _program(session: AsyncSession) -> uuid.UUID:
    organization_id, program_id = uuid.uuid4(), uuid.uuid4()
    await session.execute(insert(catalog.OrganizationModel).values(id=organization_id, name="ИТМО", kind="university"))
    await session.execute(
        insert(catalog.ProgramModel).values(
            id=program_id, organization_id=organization_id, name="Прикладная математика", level="bachelor"
        )
    )
    return program_id


async def test_user_has_at_most_one_active_goal(db_session: AsyncSession) -> None:
    user_id = await _user(db_session)
    await _goal(db_session, user_id, status="archived")
    await _goal(db_session, user_id, status="active")

    with pytest.raises(IntegrityError, match="uq_goals_user_id_active"):
        await _goal(db_session, user_id, status="active")


async def test_goal_variant_points_to_exactly_one_target(db_session: AsyncSession) -> None:
    goal_id = await _goal(db_session, await _user(db_session))
    program_id = await _program(db_session)
    await db_session.execute(
        insert(planning.GoalVariantModel).values(goal_id=goal_id, program_id=program_id, funding="budget", priority=1)
    )

    with pytest.raises(IntegrityError, match="exactly_one_target"):
        await db_session.execute(insert(planning.GoalVariantModel).values(goal_id=goal_id, priority=2))


async def test_closed_lists_are_enforced_by_the_database(db_session: AsyncSession) -> None:
    user_id = await _user(db_session)

    with pytest.raises(IntegrityError, match="ck_exam_scores_kind_allowed"):
        await db_session.execute(
            insert(profile.ExamScoreModel).values(user_id=user_id, subject="math", score=80, kind="guess")
        )


async def test_exam_score_kinds_are_stored_separately(db_session: AsyncSession) -> None:
    user_id = await _user(db_session)

    for kind in ("trial", "predicted", "final"):
        await db_session.execute(
            insert(profile.ExamScoreModel).values(user_id=user_id, subject="math", score=80, kind=kind)
        )


async def test_notifications_are_not_duplicated_even_without_a_step(db_session: AsyncSession) -> None:
    user_id = await _user(db_session)
    digest = {
        "user_id": user_id,
        "kind": "weekly_digest",
        "step_id": None,
        "scheduled_at": datetime(2027, 1, 4, 9, 0, tzinfo=UTC),
    }
    await db_session.execute(insert(accompaniment.NotificationModel).values(**digest))

    with pytest.raises(IntegrityError, match="uq_notifications"):
        await db_session.execute(insert(accompaniment.NotificationModel).values(**digest))


async def test_organization_aliases_default_to_empty_list(db_session: AsyncSession) -> None:
    await _program(db_session)

    aliases = await db_session.scalar(text("SELECT aliases FROM organizations"))

    assert aliases == []


def test_schema_documentation_is_up_to_date() -> None:
    """docs/database.md is generated from the models. Refresh it with `make schema-docs`."""
    assert export_schema_docs.TARGET.read_text() == export_schema_docs.render()
