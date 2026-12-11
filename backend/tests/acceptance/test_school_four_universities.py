"""Scenario 1. A tenth-grader: onboarding, a goal with four universities, three strategies, a shared
step with a priority, the calendar subscription, a reminder in Telegram, the event "the university
changed its admission rules" and the rebuilt plan the person accepts."""

from datetime import date, timedelta

from litestar import Litestar
from litestar.testing import AsyncTestClient
from sqlalchemy import delete, update

from evaluation.dataset import GoalSpec
from evaluation.world import CatalogIndex
from tests.acceptance.conftest import CHAT_ID, Chat, at_noon, link_telegram, make_person, worker_runs
from tnavigator.db import session_scope
from tnavigator.modules.accompaniment import interface as accompaniment
from tnavigator.modules.catalog.infrastructure.models import ProgramExamRequirementModel

PROGRAMS = (
    ("НИУ ВШЭ", "Программная инженерия"),
    ("Университет ИТМО", "Компьютерные технологии"),
    ("Центральный университет", "Разработка программного обеспечения"),
    ("МФТИ", "Прикладная математика и информатика"),
)
CHANGED = PROGRAMS[3]
RULE_CHANGE = "МФТИ больше не принимает информатику: нужна физика"
PHYSICS = "Подготовка к ЕГЭ по физике"


async def university_changes_its_rules(index: CatalogIndex) -> None:
    """What the crawler does when it sees new admission rules: the catalog changes and an event is recorded."""
    program_id = index.program(*CHANGED)
    rules = ProgramExamRequirementModel
    async with session_scope() as session:
        await session.execute(delete(rules).where(rules.program_id == program_id, rules.subject == "informatics"))
        await session.execute(
            update(rules).where(rules.program_id == program_id, rules.subject == "physics").values(choice_group=None)
        )
        await accompaniment.record_event(
            session,
            type=accompaniment.EventType.RULE_CHANGED,
            origin=accompaniment.EventOrigin.CRAWLER,
            program_id=program_id,
            payload={"title": " · ".join(CHANGED), "summary": RULE_CHANGE},
        )


async def test_tenth_grader_with_four_universities_goes_through_a_rule_change(  # noqa: PLR0915 - one scenario
    client: AsyncTestClient[Litestar], catalog_index: CatalogIndex, chat: Chat
) -> None:
    pupil = make_person(
        client,
        catalog_index,
        id="acceptance-school",
        answers={
            "track": "school",
            "grade": 10,
            "region": "Пермь",
            "hours_per_week": 16,
            "paid_prep": False,
            "paid_tuition": False,
            "format": "any",
        },
        goal=GoalSpec(type="university", title="Поступить на программирование", programs=PROGRAMS),
    )

    # Onboarding and a goal with four universities in the order of preference.
    await pupil.onboard()
    goal = await pupil.set_goal()
    assert [variant["priority"] for variant in goal["variants"]] == [1, 2, 3, 4]
    assert len({variant["label"].split(" · ")[0] for variant in goal["variants"]}) == 4
    variant_ids = {variant["id"] for variant in goal["variants"]}

    # Three strategies to compare.
    proposals = await pupil.propose()
    routes = {version["strategy"]: version for version in proposals["versions"]}
    assert set(routes) == {"exams", "olympiads", "combined"}, proposals["skipped"]
    assert len({tuple(step["title"] for step in route["steps"]) for route in routes.values()}) == 3
    for route in routes.values():
        assert route["metrics"]["hours_per_week"] <= 16
        assert not route["metrics"]["uncovered"], "every university of the goal is reached"

    # A shared step serves several universities at once and goes before the steps that serve one.
    combined = routes["combined"]
    shared = [step for step in combined["steps"] if set(step["serves_variant_ids"]) == variant_ids]
    single = [step for step in combined["steps"] if len(step["serves_variant_ids"]) == 1]
    assert shared and single
    assert min(step["priority"] for step in shared) > max(step["priority"] for step in single)
    assert combined["metrics"]["shared_steps"] >= len(shared)
    status, accepted = await pupil.accept(combined, None)
    assert status == 200

    # The calendar subscription holds the deadlines of the accepted plan.
    link = (await pupil.call("GET", "/api/accompaniment/calendar"))["url"]
    feed = await client.get(link[link.index("/api/") :])
    assert feed.status_code == 200
    assert feed.headers["content-type"].startswith("text/calendar")
    with_deadline = [step for step in accepted["steps"] if step["deadline_on"]]
    nearest = min(with_deadline, key=lambda step: step["deadline_on"])
    assert feed.text.count("BEGIN:VEVENT") >= 1
    assert nearest["deadline_on"].replace("-", "") in feed.text

    # A week before the nearest deadline the bot reminds about it in Telegram.
    await link_telegram(pupil, chat)
    deadline = date.fromisoformat(nearest["deadline_on"])
    assert await worker_runs(chat, pupil.user_id, at_noon(deadline - timedelta(days=7))) == 1
    assert chat.last.chat_id == CHAT_ID
    assert str(chat.last.text).startswith(f"Через 7 дней дедлайн: {nearest['title']}.")
    await pupil.mark_step(nearest["id"], "done")

    # The university changes its rules. The plan is rebuilt, the bot tells about it, the site shows what changed.
    await university_changes_its_rules(catalog_index)
    await worker_runs(chat, pupil.user_id, at_noon(deadline - timedelta(days=6)))
    notice = str(chat.last.text)
    assert notice.startswith(f"Изменились условия: {RULE_CHANGE}."), notice
    assert "можно принять или отклонить" in notice
    change = (await pupil.call("GET", "/api/accompaniment/changes"))[0]
    assert (change["type"], change["origin"], change["outcome"]) == ("rule_changed", "crawler", "proposed")
    waiting = await pupil.plan()
    assert waiting["accepted"]["id"] == accepted["id"], "nothing changes until the person agrees"
    proposed = next(version for version in waiting["proposed"] if version["id"] == change["plan_version_id"])
    assert PHYSICS not in {step["title"] for step in accepted["steps"]}
    assert PHYSICS in {step["title"] for step in proposed["steps"]}

    # The person accepts the rebuilt plan. What is done stays done.
    status, rebuilt = await pupil.accept(proposed, waiting["accepted"]["number"])
    assert status == 200
    current = (await pupil.plan())["accepted"]
    assert current["id"] == rebuilt["id"]
    assert {step["title"]: step["status"] for step in current["steps"]}[nearest["title"]] == "done"
    assert (await pupil.call("GET", "/api/accompaniment/changes"))[0]["version_status"] == "accepted"
    assert await pupil.call("GET", f"/api/planning/plan/versions/{rebuilt['id']}/validation") == []
