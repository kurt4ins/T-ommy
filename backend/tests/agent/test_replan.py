"""Words for a rebuilt plan: the summary of the new version and the explanation in the dialog."""

import uuid
from collections.abc import Callable
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.agent.conftest import (
    Client,
    Conversation,
    Neighbours,
    ScriptedModel,
    answer,
    call,
    calls,
    finished,
    messages_of,
    say,
    steps_of,
    tool_calls,
)
from tests.planning.conftest import accept, create_university_goal, propose
from tests.planning.world import uid
from tnavigator.modules.agent import interface as agent
from tnavigator.modules.agent.application.ports import ModelReply
from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning import interface as planning
from tnavigator.modules.planning.infrastructure.models import PlanModel, PlanVersionModel

type UseModel = Callable[..., ScriptedModel]


async def rebuilt(
    client: Client,
    session: AsyncSession,
    world: Neighbours,
    user_id: uuid.UUID,
    *,
    archive: str | None = None,
    start_run: bool = True,
) -> tuple[planning.ReplanOutcome, uuid.UUID | None]:
    """An accepted plan, a change in the catalog, the rebuild by planning and the hook that starts the agent."""
    await create_university_goal(client)
    await accept(client, (await propose(client, strategies=["combined"]))["versions"][0])
    plan = (await session.scalars(select(PlanModel))).one()
    if archive:
        world.catalog.change(archive, status=catalog.OpportunityStatus.ARCHIVED)
        event = planning.ReplanEvent("rule_changed", opportunity_id=uid(archive))
    else:
        world.catalog.change("course_math", deadline_on=date(2027, 5, 10))
        event = planning.ReplanEvent("deadline_moved", opportunity_id=uid("course_math"))
    event_id = await world.events.record_event(session, type=event.type, origin="crawler")
    outcome = await planning.replan(session, plan.id, event, trigger_event_id=event_id)
    run_id = None
    if start_run:
        run_id = await agent.start_run(
            session, user_id=user_id, trigger=agent.RunTrigger.REPLAN, goal_id=plan.goal_id, trigger_event_id=event_id
        )
    await session.commit()
    return outcome, run_id


def validate(conversation: Conversation) -> ModelReply:
    return call("validate_version", version_id=conversation.result("get_replan_result")["version"]["id"])


REPLAN_SCRIPT = (calls("get_replan_result"), say("Изменился каталог."), validate, say("Версия проходит проверку."))


async def test_moved_deadline_is_explained_and_the_version_gets_the_agents_summary(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    def explain(conversation: Conversation) -> ModelReply:
        change = conversation.result("get_replan_result")["version"]["diff"]["changed"][0]
        return answer(
            summary="Сдвинулся срок курса по математике",
            message=f"У курса course_math новый срок: {change['to']['deadline_on']}. "
            "План уже обновлён, остальное без изменений.",
        )

    use_model(*REPLAN_SCRIPT, explain)

    outcome, run_id = await rebuilt(client, db_session, agent_world, schoolgirl)
    assert outcome.resolution is planning.ReplanResolution.AUTO_APPLIED
    assert outcome.version is not None
    assert run_id is not None
    run = await finished(run_id)

    assert (run.status, run.trigger, run.error) == ("succeeded", "replan", None)
    db_session.expire_all()
    version = await db_session.get(PlanVersionModel, outcome.version.id)
    assert version is not None
    assert (version.summary, version.agent_run_id, version.status) == (
        "Сдвинулся срок курса по математике",
        run_id,
        "accepted",
    )
    assert await messages_of(db_session, schoolgirl) == [
        ("assistant", "У курса course_math новый срок: 2027-05-10. План уже обновлён, остальное без изменений.")
    ]
    assert await tool_calls(db_session, run_id) == [
        ("understand", "get_replan_result"),
        ("check", "validate_version"),
    ]
    view = await agent.get_run(db_session, run_id)
    assert view is not None
    assert view.completed_stages == (agent.Stage.UNDERSTAND, agent.Stage.CHECK, agent.Stage.EXPLAIN)
    # The new version is in force already: there is nothing to confirm.
    assert view.proposal_version_ids == ()
    chat = (await client.get("/api/agent/chat")).json()
    assert chat["messages"][0]["proposal_version_id"] is None


async def test_rebuild_that_waits_for_a_decision_comes_to_the_dialog_with_the_version_to_confirm(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    model = use_model(
        *REPLAN_SCRIPT,
        answer(
            summary="Олимпиада ИТМО больше не проводится",
            message="Олимпиада ИТМО закрыта, я убрал её из плана. Сделанное сохраняется. Посмотри и подтверди.",
        ),
    )

    outcome, run_id = await rebuilt(client, db_session, agent_world, schoolgirl, archive="olymp_itmo")
    assert outcome.resolution is planning.ReplanResolution.PROPOSED
    assert outcome.version is not None
    assert run_id is not None
    await finished(run_id)

    chat = (await client.get("/api/agent/chat")).json()
    assert [(m["role"], m["proposal_version_id"]) for m in chat["messages"]] == [("assistant", str(outcome.version.id))]
    stored = (await client.get(f"/api/planning/plan/versions/{outcome.version.id}")).json()
    assert (stored["status"], stored["summary"]) == ("proposed", "Олимпиада ИТМО больше не проводится")
    assert "Новая версия ждёт решения человека" in model.instructions()[-1]


async def test_explanation_with_made_up_facts_falls_back_to_the_summary_written_by_planning(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    made_up = answer(summary="Срок перенесли на 1 июня", message="Теперь у тебя на 3 недели больше.")
    use_model(*REPLAN_SCRIPT, made_up, made_up)

    outcome, run_id = await rebuilt(client, db_session, agent_world, schoolgirl)
    assert outcome.version is not None
    assert run_id is not None
    run = await finished(run_id)

    by_planning = "Сдвинулся срок. Добавлено шагов: 0, убрано: 0, перенесено: 1, без изменений: 7"
    assert run.status == "succeeded"
    db_session.expire_all()
    version = await db_session.get(PlanVersionModel, outcome.version.id)
    assert version is not None
    assert version.summary == by_planning
    assert await messages_of(db_session, schoolgirl) == [("assistant", by_planning)]


async def test_version_is_validated_by_code_even_when_the_model_skips_the_check(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    use_model(
        say("Понятно."),
        say("Проверять нечего."),
        answer(summary="Сдвинулся срок курса", message="Срок курса сдвинулся, план обновлён."),
    )

    _, run_id = await rebuilt(client, db_session, agent_world, schoolgirl)
    assert run_id is not None
    run = await finished(run_id)

    assert run.status == "succeeded"
    by_code = [(r.stage, r.tool) for r in await steps_of(db_session, run_id) if r.input and r.input.get("by") == "code"]
    assert by_code == [("understand", "get_replan_result"), ("check", "validate_version")]


async def test_rebuilt_version_that_no_longer_passes_the_check_is_not_explained(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    def catalog_moves_on(conversation: Conversation) -> ModelReply:
        agent_world.catalog.change("course_russian", status=catalog.OpportunityStatus.ARCHIVED)
        return validate(conversation)

    use_model(calls("get_replan_result"), say("Изменился каталог."), catalog_moves_on, say("Версия не проходит."))

    outcome, run_id = await rebuilt(client, db_session, agent_world, schoolgirl, archive="olymp_itmo")
    assert outcome.version is not None
    assert run_id is not None
    run = await finished(run_id)

    assert (run.status, run.error) == ("failed", "plan_invalid")
    db_session.expire_all()
    version = await db_session.get(PlanVersionModel, outcome.version.id)
    assert version is not None
    assert version.agent_run_id is None
    assert await messages_of(db_session, schoolgirl) == []


async def test_run_without_a_rebuilt_version_has_nothing_to_explain(
    client: Client, schoolgirl: uuid.UUID, agent_world: Neighbours, use_model: UseModel, db_session: AsyncSession
) -> None:
    use_model(calls("get_replan_result"), say("Ничего не нашёл."))
    await create_university_goal(client)

    run_id = await agent.start_run(
        db_session, user_id=schoolgirl, trigger=agent.RunTrigger.REPLAN, trigger_event_id=uuid.uuid4()
    )
    await db_session.commit()
    run = await finished(run_id)

    assert (run.status, run.error) == ("failed", "nothing_to_explain")
    view = await agent.get_run(db_session, run_id)
    assert view is not None
    assert view.message == "Не нашёл изменения плана, которое нужно объяснить. Сохранённый план доступен"


async def test_rebuild_is_explained_even_when_the_person_is_over_their_own_limits(  # noqa: PLR0917
    client: Client,
    schoolgirl: uuid.UUID,
    agent_world: Neighbours,
    use_model: UseModel,
    settings: Callable[..., None],
    db_session: AsyncSession,
) -> None:
    settings(agent_runs_per_day=1)
    use_model(answer(intent="off_topic"))
    sent = await client.post("/api/agent/chat", json={"content": "Привет"})
    await finished(sent.json()["active_run"]["id"])
    assert (await client.post("/api/agent/chat", json={"content": "Ещё"})).status_code == 409
    use_model(*REPLAN_SCRIPT, answer(summary="Сдвинулся срок курса", message="Срок курса сдвинулся."))

    _, run_id = await rebuilt(client, db_session, agent_world, schoolgirl)
    assert run_id is not None

    assert (await finished(run_id)).status == "succeeded"
