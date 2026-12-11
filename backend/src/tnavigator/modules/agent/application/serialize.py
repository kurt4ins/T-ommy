"""Turns the neighbours' immutable objects into plain JSON for the model and for ``agent_run_steps``."""

import dataclasses
import uuid
from collections.abc import Mapping
from datetime import date, datetime
from enum import Enum
from typing import Any

from tnavigator.modules.catalog import interface as catalog
from tnavigator.modules.planning import interface as planning


def to_json(value: Any) -> Any:  # noqa: PLR0911 - one branch per kind of value
    """Dataclasses, ids, dates and enums as JSON values. Field names are kept."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_json(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        return {str(to_json(k)): to_json(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [to_json(v) for v in value]
    return value


def opportunity(item: catalog.Opportunity) -> dict[str, Any]:
    data: dict[str, Any] = to_json(item)
    data["organization"] = data.pop("organization_name")
    data.pop("organization_id")
    # The day is enough for the model; the time of the check only adds digits to the text.
    data["verified_on"] = item.verified_at.date().isoformat() if item.verified_at else None
    data.pop("verified_at")
    return data


def program(item: catalog.Program) -> dict[str, Any]:
    data: dict[str, Any] = to_json(item)
    data["organization"] = data.pop("organization_name")
    data.pop("organization_id")
    return data


def plan_error(error: planning.PlanError) -> dict[str, Any]:
    return {
        "code": error.code.value,
        "message": error.message,
        "step": str(error.step_key) if error.step_key else None,
        "details": to_json(error.details),
    }


def draft(item: planning.PlanDraft) -> dict[str, Any]:
    return {
        "strategy": item.strategy.value,
        "valid": not item.errors and bool(item.steps),
        "steps_count": len(item.steps),
        "steps": [to_json(step) for step in item.steps],
        "errors": [plan_error(e) for e in item.errors],
        "metrics": to_json(item.metrics),
        "uncovered": to_json(item.uncovered),
        "unconfirmed": to_json(item.unconfirmed),
    }


def version(item: planning.PlanVersion) -> dict[str, Any]:
    data: dict[str, Any] = to_json(item)
    data.pop("edges")
    data["created_on"] = item.created_at.date().isoformat() if item.created_at else None
    data.pop("created_at")
    for step, source in zip(data["steps"], item.steps, strict=True):
        step["completed_on"] = source.completed_at.date().isoformat() if source.completed_at else None
        step.pop("completed_at")
    return data
