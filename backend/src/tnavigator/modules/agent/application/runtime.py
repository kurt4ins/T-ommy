"""Everything one run carries from stage to stage."""

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from tnavigator.modules.agent.application.ports import ChatModel
from tnavigator.modules.agent.application.recorder import Recorder, SessionScope
from tnavigator.modules.agent.domain.grounding import FactLedger
from tnavigator.modules.agent.domain.limits import Budget, RunLimits
from tnavigator.modules.agent.domain.values import Intent, RunTrigger, Stage
from tnavigator.modules.planning import interface as planning


@dataclass(frozen=True, slots=True)
class PendingProposal:
    """A route that passed the check as a draft and waits to be stored when the run ends."""

    strategy: planning.Strategy
    candidate_ids: tuple[uuid.UUID, ...] | None
    exclude_ids: tuple[uuid.UUID, ...]
    hours_per_week: int | None
    draft: dict[str, Any]

    @property
    def signature(self) -> frozenset[str]:
        """What the route consists of. Two strategies with the same steps are one route."""
        return frozenset(str(step["opportunity_id"] or step["title"]) for step in self.draft["steps"])


@dataclass(frozen=True, slots=True)
class PendingEvent:
    """News of the person that is recorded as an event when the run ends."""

    type: str
    payload: dict[str, Any]


@dataclass(slots=True)
class Outcome:
    """What the run gives out. Stored only after every check has passed."""

    message: str | None = None
    route_texts: dict[str, dict[str, str | None]] = field(default_factory=dict)
    """Strategy to the model's ``summary`` and ``risk`` for its route."""
    replan_summary: str | None = None
    suggestions: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class Runtime:
    run_id: uuid.UUID
    user_id: uuid.UUID
    trigger: RunTrigger
    goal_id: uuid.UUID | None
    model: ChatModel
    limits: RunLimits
    recorder: Recorder
    scope: SessionScope
    inputs: dict[str, Any]
    """What the run was started with: the id of the event for a rebuild, the text of the message for a chat."""
    budget: Budget = field(init=False)
    ledger: FactLedger = field(default_factory=FactLedger)
    messages: list[dict[str, Any]] = field(default_factory=list)
    started: float = field(default_factory=time.monotonic)
    stage: Stage = Stage.UNDERSTAND
    seen: dict[str, dict[str, Any]] = field(default_factory=dict)
    """The latest successful result of every tool, by tool name."""
    pending: list[PendingProposal] = field(default_factory=list)
    invalid: list[dict[str, Any]] = field(default_factory=list)
    """Errors of the latest proposal that did not pass the check, for the repair."""
    stop_stage: bool = False
    events: list[PendingEvent] = field(default_factory=list)
    intent: Intent | None = None
    replan_version_id: uuid.UUID | None = None
    outcome: Outcome = field(default_factory=Outcome)

    def __post_init__(self) -> None:
        self.budget = Budget(self.limits)

    def elapsed(self) -> float:
        return time.monotonic() - self.started
