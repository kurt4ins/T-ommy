"""The stored form of a record (``opportunity_versions.snapshot``) and the difference between two of them."""

import json
from typing import Any

from tnavigator.modules.catalog.domain.extraction import (
    DATE_FIELDS,
    SCALAR_FIELDS,
    ExtractedOpportunity,
    ProgramRef,
    title_key,
)

OUTCOME_FIELDS = (
    "type",
    "condition",
    "confirm_min_score",
    "skill_code",
    "level",
    "program_id",
    "subject",
    "points",
    "next_opportunity_id",
)
REQUIREMENT_FIELDS = ("type", "skill_code", "min_level", "value")
# An outcome keeps its row (and its id, which plans refer to) while these stay the same.
OUTCOME_IDENTITY = ("type", "condition", "program_id", "subject", "skill_code", "next_opportunity_id")

type Snapshot = dict[str, Any]


def _sorted(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda row: json.dumps(row, sort_keys=True, ensure_ascii=False))


def _scalars(item: ExtractedOpportunity) -> dict[str, Any]:
    values: dict[str, Any] = {name: getattr(item, name) for name in SCALAR_FIELDS}
    values["kind"] = item.kind.value
    for name in DATE_FIELDS:
        values[name] = values[name].isoformat() if values[name] else None
    return values


def _requirements(item: ExtractedOpportunity) -> list[dict[str, Any]]:
    return _sorted(
        [
            {"type": r.type.value, "skill_code": r.skill_code, "min_level": r.min_level, "value": r.value}
            for r in item.requirements
        ]
    )


def comparable(item: ExtractedOpportunity) -> dict[str, Any]:
    """What two independent extraction runs must agree on: every value, but not the quotes."""
    outcomes = [
        {
            "type": o.type.value,
            "condition": o.condition.value if o.condition else None,
            "confirm_min_score": o.confirm_min_score,
            "skill_code": o.skill_code,
            "level": o.level,
            "program": [title_key(o.program.organization), title_key(o.program.name)] if o.program else None,
            "subject": o.subject,
            "points": o.points,
            "next_title": title_key(o.next_title) if o.next_title else None,
        }
        for o in item.outcomes
    ]
    return {**_scalars(item), "requirements": _requirements(item), "outcomes": _sorted(outcomes)}


def build_snapshot(
    item: ExtractedOpportunity,
    *,
    url: str,
    program_ids: dict[ProgramRef, str],
    next_ids: dict[str, str],
) -> tuple[Snapshot, list[str]]:
    """Snapshot of an extracted record plus the outcomes left out because their program is not in the catalog."""
    unresolved: list[str] = []
    outcomes: list[dict[str, Any]] = []
    for o in item.outcomes:
        program_id = None
        if o.program is not None:
            program_id = program_ids.get(o.program)
            if program_id is None:
                unresolved.append(
                    f"outcome: program {o.program.organization!r} / {o.program.name!r} is not in the catalog"
                )
                continue
        outcomes.append(
            {
                "type": o.type.value,
                "condition": o.condition.value if o.condition else None,
                "confirm_min_score": o.confirm_min_score,
                "skill_code": o.skill_code,
                "level": o.level,
                "program_id": program_id,
                "subject": o.subject,
                "points": o.points,
                "next_opportunity_id": next_ids.get(title_key(o.next_title)) if o.next_title else None,
            }
        )
    snapshot = {**_scalars(item), "url": url, "requirements": _requirements(item), "outcomes": _sorted(outcomes)}
    return snapshot, unresolved


def canonical(snapshot: Snapshot) -> Snapshot:
    """Same content, stable order: two snapshots describe the same record iff their canonical forms are equal."""
    return {
        **{name: snapshot.get(name) for name in SCALAR_FIELDS},
        "requirements": _sorted([{k: r.get(k) for k in REQUIREMENT_FIELDS} for r in snapshot.get("requirements", [])]),
        "outcomes": _sorted([{k: o.get(k) for k in OUTCOME_FIELDS} for o in snapshot.get("outcomes", [])]),
    }


def diff(old: Snapshot, new: Snapshot) -> dict[str, Any]:
    """``{field: {"old": ..., "new": ...}}`` for every field that differs. Empty when nothing changed."""
    before, after = canonical(old), canonical(new)
    return {name: {"old": before[name], "new": after[name]} for name in after if before[name] != after[name]}


def is_date_only(changes: dict[str, Any]) -> bool:
    """True when only dates moved: such a change is a moved deadline, anything else is a changed rule."""
    return bool(changes) and set(changes) <= set(DATE_FIELDS)


def affected_program_ids(old: Snapshot, new: Snapshot) -> list[str]:
    ids = {o.get("program_id") for snap in (old, new) for o in snap.get("outcomes", [])}
    return sorted(i for i in ids if i)
