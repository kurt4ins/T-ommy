"""Scenario 2. A college student: an internship as the goal, a route, "did not pass the selection"
reported through the bot, and a rebuilt plan that keeps what is already done."""

from datetime import date

from litestar import Litestar
from litestar.testing import AsyncTestClient

from evaluation.dataset import GoalSpec
from evaluation.world import CatalogIndex
from tests.acceptance.conftest import CHAT_ID, Chat, at_noon, link_telegram, make_person, worker_runs
from tnavigator.modules.accompaniment.domain import messages

INTERNSHIP = "Стажировка разработчиком в Т-Банке"
OTHER_INTERNSHIP = "Стажировка в VK для студентов колледжей"
SELECTION = "Отборочный тест на стажировку в Т-Банке"


async def test_college_student_fails_the_selection_and_keeps_the_progress(
    client: AsyncTestClient[Litestar], catalog_index: CatalogIndex, chat: Chat
) -> None:
    student = make_person(
        client,
        catalog_index,
        id="acceptance-spo",
        answers={
            "track": "spo",
            "grade": 2,
            "region": "Москва",
            "hours_per_week": 8,
            "paid_prep": False,
            "paid_tuition": False,
            "format": "any",
        },
        goal=GoalSpec(
            type="internship", title="Стажировка разработчиком", opportunities=(INTERNSHIP, OTHER_INTERNSHIP)
        ),
    )

    # Onboarding, the goal and a route to it.
    await student.onboard()
    goal = await student.set_goal()
    assert [variant["label"] for variant in goal["variants"]] and goal["type"] == "internship"
    proposals = await student.propose()
    route = proposals["versions"][0]
    titles = [step["title"] for step in route["steps"]]
    assert titles.index(SELECTION) < titles.index(INTERNSHIP), "the selection the internship requires comes first"
    assert titles.index(SELECTION) > 0, "something prepares the person for the selection"
    assert OTHER_INTERNSHIP in titles
    status, _ = await student.accept(route, None)
    assert status == 200

    # Through the autumn the person does the courses of the route and marks them on the site.
    await link_telegram(student, chat)
    assert chat.replies == [messages.LINKED]
    plan = await student.plan()
    courses = [s for s in plan["accepted"]["steps"] if s["title"] not in (SELECTION, INTERNSHIP, OTHER_INTERNSHIP)]
    assert courses
    for course in courses:
        await student.mark_step(course["id"], "done")
    await worker_runs(chat, student.user_id, at_noon(date(2026, 12, 21)))
    selection = next(step for step in (await student.plan())["accepted"]["steps"] if step["title"] == SELECTION)
    assert selection["status"] == "planned"

    # The day after the selection's deadline the bot asks how it went, and the person answers "did not make it".
    deadline = date.fromisoformat(selection["deadline_on"])
    asked_on = date.fromordinal(deadline.toordinal() + 1)
    await worker_runs(chat, student.user_id, at_noon(asked_on))
    question = chat.last
    assert question.chat_id == CHAT_ID
    assert SELECTION in str(question.text) and "Как всё прошло?" in str(question.text)
    await chat.tap(chat.button(question, "Не сделал"))
    assert chat.last_edit.text == messages.marked_failed(SELECTION).text

    # The event rebuilds the plan and the bot says so. The person accepts the new version on the site.
    await worker_runs(chat, student.user_id, at_noon(asked_on))
    notice = str(chat.last.text)
    assert notice.startswith(f"Записан результат шага: {SELECTION}."), notice
    assert "всё сделанное сохранено" in notice
    changes = await student.call("GET", "/api/accompaniment/changes")
    failed = next(change for change in changes if change["type"] == "step_result")
    assert (failed["origin"], failed["outcome"], failed["version_status"]) == ("user", "proposed", "proposed")
    waiting = await student.plan()
    proposed = next(version for version in waiting["proposed"] if version["id"] == failed["plan_version_id"])
    status, rebuilt = await student.accept(proposed, waiting["accepted"]["number"])
    assert status == 200

    # Progress is kept: every finished course is still done. The failed selection stays in the history
    # as failed and is not planned again.
    statuses = {step["title"]: step["status"] for step in rebuilt["steps"]}
    assert {course["title"] for course in courses} == {title for title, status in statuses.items() if status == "done"}
    assert statuses[SELECTION] == "failed"
    assert INTERNSHIP not in statuses, "the internship behind the failed selection is out of reach this year"
    assert statuses[OTHER_INTERNSHIP] == "planned", "the other internship of the goal stays in the plan"
    assert (await student.plan())["accepted"]["id"] == rebuilt["id"]
