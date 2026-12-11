"""Business errors of the agent module."""

from tnavigator.errors import ConflictError, InvalidInputError, NotFoundError


class RunNotFoundError(NotFoundError):
    code = "agent_run_not_found"
    detail = "Такого запуска нет"


class RunInProgressError(ConflictError):
    code = "agent_busy"
    detail = "Я ещё работаю над прошлым запросом. Дождись ответа и напиши снова"


class RunLimitError(ConflictError):
    code = "agent_run_limit"
    detail = "На сегодня запросы к помощнику закончились. Каталог и сохранённый план доступны"


class EmptyMessageError(InvalidInputError):
    code = "empty_message"
    detail = "Напиши сообщение"


class MessageTooLongError(InvalidInputError):
    code = "message_too_long"
    detail = "Сообщение слишком длинное. Сократи его"


class TriggerNotAllowedError(InvalidInputError):
    code = "trigger_not_allowed"
    detail = "Такой запуск нельзя начать отсюда"


class NoAcceptedRouteError(NotFoundError):
    code = "accepted_route_not_found"
    detail = "Сначала выбери маршрут, потом я распишу, как по нему идти"


class NotEnoughReactionsError(InvalidInputError):
    code = "not_enough_reactions"
    detail = "Отметь ещё несколько возможностей в ленте, и я предложу цели"
