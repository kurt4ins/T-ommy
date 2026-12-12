"""Base classes for business errors.

Modules raise subclasses of these from their domain and application layers.
The HTTP layer turns each kind into a status code in one place (``tnavigator.app``),
so domain code never mentions HTTP.
"""


class AppError(Exception):
    """A business rule was violated. ``detail`` is shown to the person as is."""

    code = "error"
    detail = "Не удалось выполнить действие"

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail or self.detail)
        if detail is not None:
            self.detail = detail


class InvalidInputError(AppError):
    code = "invalid_input"


class NotAuthenticatedError(AppError):
    code = "not_authenticated"


class NotAllowedError(AppError):
    code = "not_allowed"


class NotFoundError(AppError):
    code = "not_found"


class ConflictError(AppError):
    code = "conflict"
