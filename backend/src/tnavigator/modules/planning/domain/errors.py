"""Business errors of the planning module."""

from collections.abc import Sequence

from tnavigator.errors import ConflictError, InvalidInputError, NotFoundError
from tnavigator.modules.planning.domain.validation import PlanError


class GoalNotFoundError(NotFoundError):
    code = "goal_not_found"
    detail = "У тебя пока нет цели. Выбери её, и мы построим маршрут"


class GoalExistsError(ConflictError):
    code = "goal_exists"
    detail = "У тебя уже есть цель. Заверши её или отложи, чтобы выбрать новую"


class ProfileRequiredError(ConflictError):
    code = "profile_required"
    detail = "Сначала ответь на несколько вопросов о себе"


class VariantInvalidError(InvalidInputError):
    code = "variant_invalid"
    detail = "Такой вариант нельзя добавить к цели"


class VariantLimitError(InvalidInputError):
    code = "variant_limit"
    detail = "В цели может быть до 4 вузов и до 4 программ в каждом"


class VariantNotFoundError(NotFoundError):
    code = "variant_not_found"
    detail = "Такого варианта в цели нет"


class PlanVersionNotFoundError(NotFoundError):
    code = "plan_version_not_found"
    detail = "Такой версии плана нет"


class PlanVersionStaleError(ConflictError):
    code = "plan_version_stale"
    detail = "План успел измениться. Посмотри свежую версию и реши ещё раз"


class PlanVersionNotProposedError(ConflictError):
    code = "plan_version_not_proposed"
    detail = "Эта версия плана уже не ждёт решения"


class PlanInvalidError(InvalidInputError):
    """The plan did not pass the check by code. ``errors`` tell what to fix."""

    code = "plan_invalid"
    detail = "План не прошёл проверку, поэтому мы его не показываем"

    def __init__(self, errors: Sequence[PlanError]) -> None:
        super().__init__()
        self.errors = tuple(errors)


class StepNotFoundError(NotFoundError):
    code = "step_not_found"
    detail = "Такого шага в плане нет"


class StepAlreadyDoneError(ConflictError):
    code = "step_already_done"
    detail = "Этот шаг уже выполнен. Сделанное не отменяется"


class StepResultLockedError(ConflictError):
    code = "step_result_locked"
    detail = "Результат этого шага уже записан"


class StepResultInvalidError(InvalidInputError):
    code = "step_result_invalid"
    detail = "Не получилось разобрать результат шага"
