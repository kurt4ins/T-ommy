"""The evaluation set: synthetic people, the events that happen to them and the catalog supplement."""

import json
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

DATASET_DIR = Path(__file__).resolve().parent / "dataset"


class CatalogMode(StrEnum):
    VERIFIED = "verified"
    """Only the hand-verified data set of the catalog (``catalog.load_fixture_catalog``)."""
    EXTENDED = "extended"
    """The verified data set plus the synthetic supplement of this package."""


@dataclass(frozen=True, slots=True)
class GoalSpec:
    type: str
    title: str
    programs: tuple[tuple[str, str], ...] = ()
    """(organization, program name) in the order of preference."""
    opportunities: tuple[str, ...] = ()
    """Titles of internships for an internship goal."""
    funding: str = "budget"


@dataclass(frozen=True, slots=True)
class PersonSpec:
    id: str
    about: str
    catalog: CatalogMode
    """The smallest catalog the person's goal can be set in."""
    answers: dict[str, Any]
    """The onboarding answers, as the profile API takes them."""
    goal: GoalSpec
    skills: dict[str, int] = field(default_factory=dict)
    exam_scores: tuple[dict[str, Any], ...] = ()
    achievements: tuple[dict[str, str], ...] = ()
    likes: tuple[str, ...] = ()
    dislikes: tuple[str, ...] = ()
    prefers: str | None = None
    """The strategy the person picks among the offered routes. Without it they take the fullest one."""

    @property
    def track(self) -> str:
        return str(self.answers["track"])


@dataclass(frozen=True, slots=True)
class EventSpec:
    id: str
    about: str
    source: str
    """Which of the four sources of events it stands for: crawler, user, system or staff."""
    action: str
    params: dict[str, Any] = field(default_factory=dict)
    catalog: CatalogMode = CatalogMode.VERIFIED
    done_before: int = 1
    """How many steps each person finishes before the event, so that there is progress to keep."""


def _read(name: str) -> Any:
    return json.loads((DATASET_DIR / name).read_text(encoding="utf-8"))


def _goal(raw: dict[str, Any]) -> GoalSpec:
    return GoalSpec(
        type=raw["type"],
        title=raw["title"],
        programs=tuple((organization, name) for organization, name in raw.get("programs", [])),
        opportunities=tuple(raw.get("opportunities", [])),
        funding=raw.get("funding", "budget"),
    )


def load_people() -> list[PersonSpec]:
    return [
        PersonSpec(
            id=raw["id"],
            about=raw["about"],
            catalog=CatalogMode(raw["catalog"]),
            answers=raw["answers"],
            goal=_goal(raw["goal"]),
            skills=raw.get("skills", {}),
            exam_scores=tuple(raw.get("exam_scores", [])),
            achievements=tuple(raw.get("achievements", [])),
            likes=tuple(raw.get("likes", [])),
            dislikes=tuple(raw.get("dislikes", [])),
            prefers=raw.get("prefers"),
        )
        for raw in _read("profiles.json")["people"]
    ]


def load_events() -> list[EventSpec]:
    return [
        EventSpec(
            id=raw["id"],
            about=raw["about"],
            source=raw["source"],
            action=raw["action"],
            params=raw.get("params", {}),
            catalog=CatalogMode(raw.get("catalog", CatalogMode.VERIFIED.value)),
            done_before=raw.get("done_before", 1),
        )
        for raw in _read("events.json")["events"]
    ]


def load_catalog_supplement() -> dict[str, Any]:
    supplement: dict[str, Any] = _read("catalog_supplement.json")
    return supplement


def fits(needed: CatalogMode, mode: CatalogMode) -> bool:
    """Whether something that needs ``needed`` can be played in a run on ``mode``."""
    return needed is CatalogMode.VERIFIED or mode is CatalogMode.EXTENDED
