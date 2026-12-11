"""The ceiling of one run: model calls, tokens and time. When it is hit, the run ends without a result."""

from dataclasses import dataclass, field

from tnavigator.modules.agent.domain.values import FailureCode


@dataclass(frozen=True, slots=True)
class RunLimits:
    max_model_calls: int
    max_tokens: int
    max_seconds: float
    stage_max_steps: int
    """Model calls inside one stage before the stage is closed."""
    repair_attempts: int
    """How many times a plan that did not pass the check may be fixed."""


class RunFailedError(Exception):
    """The run cannot give a result. ``code`` says why; nothing unchecked is given out."""

    def __init__(self, code: FailureCode, technical: str | None = None, *, advice: str = "") -> None:
        super().__init__(technical or code.value)
        self.code = code
        self.technical = technical
        self.advice = advice
        """Words added to the standard line for the person, for example the choice they have."""


class LimitExceededError(RunFailedError):
    def __init__(self, what: str) -> None:
        super().__init__(FailureCode.LIMIT_EXCEEDED, what)


@dataclass(slots=True)
class Budget:
    """Counts what a run has spent. ``elapsed`` is given by the caller, so the rule needs no clock."""

    limits: RunLimits
    model_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    _spent_per_stage: dict[str, int] = field(default_factory=dict)

    def before_model_call(self, elapsed_seconds: float) -> None:
        """Raises when one more model call would go over the ceiling."""
        if self.model_calls >= self.limits.max_model_calls:
            raise LimitExceededError(f"model calls: {self.model_calls}")
        if self.tokens_in + self.tokens_out >= self.limits.max_tokens:
            raise LimitExceededError(f"tokens: {self.tokens_in + self.tokens_out}")
        if elapsed_seconds >= self.limits.max_seconds:
            raise LimitExceededError(f"seconds: {elapsed_seconds:.0f}")

    def after_model_call(self, tokens_in: int, tokens_out: int) -> None:
        self.model_calls += 1
        self.tokens_in += tokens_in
        self.tokens_out += tokens_out
