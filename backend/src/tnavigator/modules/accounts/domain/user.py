"""The account: who a person is to the service, and the rules of registration."""

import re
import uuid
from dataclasses import dataclass
from datetime import datetime

from tnavigator.errors import ConflictError, InvalidInputError, NotAuthenticatedError, NotFoundError

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_EMAIL_LENGTH = 320

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")


@dataclass(frozen=True, slots=True)
class User:
    id: uuid.UUID
    email: str
    is_staff: bool
    age_confirmed_at: datetime
    consent_at: datetime
    created_at: datetime


class InvalidEmailError(InvalidInputError):
    code = "invalid_email"
    detail = "Проверь адрес почты"


class WeakPasswordError(InvalidInputError):
    code = "weak_password"
    detail = f"Пароль должен быть от {MIN_PASSWORD_LENGTH} до {MAX_PASSWORD_LENGTH} символов"


class AgeNotConfirmedError(InvalidInputError):
    code = "age_not_confirmed"
    detail = "Сервис доступен с 14 лет. Подтверди возраст, чтобы продолжить"


class ConsentRequiredError(InvalidInputError):
    code = "consent_required"
    detail = "Чтобы продолжить, нужно согласие на обработку данных"


class EmailTakenError(ConflictError):
    code = "email_taken"
    detail = "Эта почта уже зарегистрирована. Попробуй войти"


class InvalidCredentialsError(NotAuthenticatedError):
    code = "invalid_credentials"
    detail = "Неверная почта или пароль"


class UserNotFoundError(NotFoundError):
    code = "user_not_found"
    detail = "Пользователь не найден"


class TelegramLinkCodeInvalidError(InvalidInputError):
    code = "telegram_link_code_invalid"
    detail = "Код не подошёл или устарел. Получи новый в профиле"


class TelegramChatTakenError(ConflictError):
    code = "telegram_chat_taken"
    detail = "Этот Telegram уже привязан к другому аккаунту"


def normalize_email(raw: str) -> str:
    """Email is compared case-insensitively, so it is stored lowercased."""
    email = raw.strip().lower()
    if len(email) > MAX_EMAIL_LENGTH or not _EMAIL_RE.fullmatch(email):
        raise InvalidEmailError
    return email


def check_registration(*, password: str, age_confirmed: bool, consent: bool) -> None:
    """A person registers only after confirming they are 14+ and giving consent."""
    if not age_confirmed:
        raise AgeNotConfirmedError
    if not consent:
        raise ConsentRequiredError
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise WeakPasswordError
