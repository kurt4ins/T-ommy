"""Password hashing with Argon2id. Hashing is CPU-bound, so it runs in a worker thread."""

from anyio import to_thread
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()

# Verified when the email is unknown, so that the response time does not reveal which emails exist.
_DUMMY_HASH = _hasher.hash("tnavigator-dummy-password")


async def hash_password(password: str) -> str:
    return await to_thread.run_sync(_hasher.hash, password)


def _verify(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


async def verify_password(password_hash: str | None, password: str) -> bool:
    """Returns False for a wrong password and for ``password_hash=None`` (unknown user)."""
    matches = await to_thread.run_sync(_verify, password_hash or _DUMMY_HASH, password)
    return matches and password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)
