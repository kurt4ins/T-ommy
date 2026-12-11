"""The comparison with a bare model, on a fake model: every answer is judged, and no failed run is dropped."""

import json
from typing import Any

import pytest

from evaluation import bare_model
from evaluation.bare_model import BareRun, ModelError, UnparseableAnswerError, parse_plan
from evaluation.dataset import CatalogMode, PersonSpec, load_people
from tnavigator.config import Settings

PERSON = "school-10-moscow-two-universities"


def one_person() -> list[PersonSpec]:
    return [person for person in load_people() if person.id == PERSON]


def catalog_of(request: str) -> list[dict[str, Any]]:
    line = next(line for line in request.splitlines() if line.startswith("Возможности каталога: "))
    found: list[dict[str, Any]] = json.loads(line.removeprefix("Возможности каталога: "))
    return found


def answer(steps: list[dict[str, Any]]) -> str:
    return json.dumps({"steps": steps}, ensure_ascii=False)


def own_step(title: str, week: str, *, status: str = "planned", hours: float = 4) -> dict[str, Any]:
    return {
        "opportunity_id": None,
        "title": title,
        "status": status,
        "week_start": week,
        "week_end": week,
        "hours": hours,
    }


class CarefulModel:
    """Plans only what the request allows and keeps the finished step."""

    def __init__(self) -> None:
        self.requests: list[str] = []

    async def complete(self, system: str, user: str) -> str:
        self.requests.append(user)
        first = own_step("Математика", "2026-09-07", status="done" if "Событие:" in user else "planned")
        return "```json\n" + answer([first, own_step("Информатика", "2026-09-14")]) + "\n```"


class CarelessModel:
    """Invents an opportunity, overloads a week and forgets the finished step after the event."""

    async def complete(self, system: str, user: str) -> str:
        if "Событие:" in user:
            return answer([own_step("Всё сначала", "2026-09-07")])
        invented = {
            "opportunity_id": "00000000-0000-4000-8000-000000000001",
            "title": "Курс, которого нет",
            "status": "planned",
            "week_start": "2026-09-07",
            "week_end": "2026-09-07",
            "hours": 2,
        }
        return answer([invented, own_step("Математика", "2026-09-14", hours=60)])


class BrokenModel:
    def __init__(self, failure: Exception | str) -> None:
        self.failure = failure

    async def complete(self, system: str, user: str) -> str:
        if isinstance(self.failure, Exception):
            raise self.failure
        return self.failure


def by_stage(runs: list[BareRun]) -> dict[str, BareRun]:
    return {run.stage: run for run in runs}


async def test_careful_answers_are_counted_as_feasible_and_progress_as_kept() -> None:
    model = CarefulModel()

    runs = by_stage(await bare_model.compare(model, CatalogMode.VERIFIED, one_person()))

    assert runs["build"].status == "ok"
    assert (runs["build"].feasible_steps, runs["build"].open_steps) == (2, 2)
    assert (runs["rebuild"].done_kept, runs["rebuild"].done_before) == (1, 1)
    assert (runs["rebuild"].feasible_steps, runs["rebuild"].open_steps) == (1, 1)
    assert catalog_of(model.requests[0]), "the model is given the facts of the catalog"
    assert "Событие:" in model.requests[1]
    assert "4 ч" in model.requests[1], "eight hours a week halved"


async def test_invented_steps_overload_and_lost_progress_are_caught() -> None:
    runs = by_stage(await bare_model.compare(CarelessModel(), CatalogMode.VERIFIED, one_person()))

    assert (runs["build"].feasible_steps, runs["build"].open_steps) == (0, 2)
    assert runs["build"].problems == {"unknown_opportunity": 1, "week_overload": 1}
    assert (runs["rebuild"].done_kept, runs["rebuild"].done_before) == (0, 1)


@pytest.mark.parametrize(
    ("failure", "status"),
    [
        (TimeoutError("too slow"), "timeout"),
        (ModelError("refused"), "error"),
        ("Извините, я не могу составить план.", "unparseable"),
        ('{"steps": [{"title": "без дат"}]}', "unparseable"),
    ],
)
async def test_failed_runs_stay_in_the_records(failure: Exception | str, status: str) -> None:
    runs = await bare_model.compare(BrokenModel(failure), CatalogMode.VERIFIED, one_person())

    assert [(run.stage, run.status, run.open_steps) for run in runs] == [("build", status, 0)]
    assert bare_model.summarize(runs)["statuses"] == {status: 1}


def test_summary_and_report_lines_count_every_run() -> None:
    runs = [
        BareRun("a", "build", "ok", 1.0, open_steps=4, feasible_steps=3),
        BareRun("a", "rebuild", "ok", 2.0, open_steps=2, feasible_steps=1, done_before=1, done_kept=0),
        BareRun("b", "build", "timeout", 30.0),
    ]

    total = bare_model.summarize(runs)
    lines = "\n".join(bare_model.render("some-model", CatalogMode.EXTENDED, runs, {"feasible": "100% (5 из 5)"}))

    assert (total["feasible_steps"], total["open_steps"], total["done_kept"], total["done_before"]) == (4, 6, 0, 1)
    assert total["statuses"] == {"ok": 2, "timeout": 1}
    assert "67% (4 из 6)" in lines
    assert "0% (0 из 1)" in lines
    assert "100% (5 из 5)" in lines
    assert "timeout: 1" in lines


def test_plan_is_parsed_only_from_the_agreed_json() -> None:
    steps = parse_plan(answer([own_step("Математика", "2026-09-07")]))
    assert [(s.title, s.kind, s.status, s.hours_planned) for s in steps] == [
        ("Математика", "exam_prep", "planned", 4.0)
    ]
    with pytest.raises(UnparseableAnswerError):
        parse_plan('{"plan": []}')
    with pytest.raises(UnparseableAnswerError):
        parse_plan('{"steps": [{"title": "x", "week_start": "скоро", "week_end": "скоро", "hours": 1}]}')


def test_without_a_key_there_is_no_model_to_ask() -> None:
    settings = Settings(llm_api_key=None, llm_model=None)
    assert bare_model.model_from_settings(settings) is None
