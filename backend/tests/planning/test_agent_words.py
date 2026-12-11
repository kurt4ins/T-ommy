"""What the agent needs from planning: withdrawing undecided proposals and writing its words into a version."""

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from tests.planning.conftest import Client, accept, create_university_goal, propose
from tnavigator.modules.agent.infrastructure.models import AgentRunModel
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.planning.infrastructure.models import PlanVersionModel


async def stored_statuses(client: Client) -> dict[int, str]:
    return {v["number"]: v["status"] for v in (await client.get("/api/planning/plan/versions")).json()}


async def test_undecided_proposals_are_withdrawn_and_the_accepted_version_stays(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    first = (await propose(client))["versions"]
    await accept(client, first[0])
    second = (await propose(client))["versions"]
    assert len(second) > 0

    withdrawn = await planning.supersede_proposals(db_session, schoolgirl)
    await db_session.commit()

    assert withdrawn == len(second)
    statuses = await stored_statuses(client)
    assert statuses[first[0]["number"]] == "accepted"
    assert {statuses[v["number"]] for v in second} == {"superseded"}
    assert (await client.get("/api/planning/plan")).json()["proposed"] == []
    # Nothing is left to withdraw.
    assert await planning.supersede_proposals(db_session, schoolgirl) == 0


async def test_nothing_is_withdrawn_for_a_person_without_a_goal_or_a_plan(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    assert await planning.supersede_proposals(db_session, schoolgirl) == 0
    await create_university_goal(client)
    assert await planning.supersede_proposals(db_session, schoolgirl) == 0
    assert await planning.supersede_proposals(db_session, uuid.uuid4()) == 0


async def test_words_of_the_agent_are_written_into_a_version_and_the_plan_is_not_touched(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    version = (await propose(client))["versions"][0]
    run = AgentRunModel(user_id=schoolgirl, trigger="build", status="running")
    db_session.add(run)
    await db_session.flush()

    described = await planning.describe_version(
        db_session,
        uuid.UUID(version["id"]),
        summary="Через экзамены: ровная нагрузка",
        risk="Мало запаса по времени",
        agent_run_id=run.id,
    )
    await db_session.commit()

    assert (described.id, described.summary) == (uuid.UUID(version["id"]), "Через экзамены: ровная нагрузка")
    assert described.metrics is not None
    assert described.metrics["risk"] == "Мало запаса по времени"
    stored = (await client.get(f"/api/planning/plan/versions/{version['id']}")).json()
    assert stored["summary"] == "Через экзамены: ровная нагрузка"
    row = await db_session.get(PlanVersionModel, uuid.UUID(version["id"]))
    assert row is not None
    assert row.agent_run_id == run.id
    # Everything the planner counted is as it was.
    assert stored["metrics"] == {**version["metrics"], "risk": "Мало запаса по времени"}
    assert (stored["status"], stored["feasibility"], stored["steps"]) == (
        version["status"],
        version["feasibility"],
        version["steps"],
    )


async def test_argument_left_out_keeps_the_stored_value(
    client: Client, schoolgirl: uuid.UUID, db_session: AsyncSession
) -> None:
    await create_university_goal(client)
    version_id = uuid.UUID((await propose(client))["versions"][0]["id"])
    await planning.describe_version(db_session, version_id, summary="Первые слова", risk="Первый риск")

    again = await planning.describe_version(db_session, version_id, summary="Вторые слова")
    untouched = await planning.describe_version(db_session, version_id)

    assert (again.summary, (again.metrics or {})["risk"]) == ("Вторые слова", "Первый риск")
    assert (untouched.summary, (untouched.metrics or {})["risk"]) == ("Вторые слова", "Первый риск")


async def test_version_that_does_not_exist_cannot_be_described(db_session: AsyncSession) -> None:
    with pytest.raises(planning.PlanVersionNotFoundError):
        await planning.describe_version(db_session, uuid.uuid4(), summary="Слова")
