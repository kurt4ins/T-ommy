"""Registration, login and the current user, through the HTTP API."""

from typing import Any

from litestar import Litestar
from litestar.testing import AsyncTestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tnavigator.modules.accounts.infrastructure.models import UserModel

type Client = AsyncTestClient[Litestar]

COOKIE = "tnav_session"


def registration(**overrides: Any) -> dict[str, Any]:
    return {
        "email": "masha@example.com",
        "password": "correct horse battery",
        "age_confirmed": True,
        "consent": True,
    } | overrides


async def test_register_creates_account_and_signs_in(client: Client, db_session: AsyncSession) -> None:
    response = await client.post("/api/accounts/register", json=registration())

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "masha@example.com"
    assert body["is_staff"] is False
    assert body["telegram_linked"] is False

    cookie_header = response.headers["set-cookie"]
    assert cookie_header.startswith(f"{COOKIE}=")
    assert "HttpOnly" in cookie_header
    assert "SameSite=lax" in cookie_header

    me = await client.get("/api/accounts/me")
    assert me.status_code == 200
    assert me.json()["id"] == body["id"]

    user = (await db_session.scalars(select(UserModel))).one()
    assert user.age_confirmed_at is not None
    assert user.consent_at is not None
    assert len(user.calendar_token) >= 32


async def test_password_is_stored_only_as_a_hash(client: Client, db_session: AsyncSession) -> None:
    await client.post("/api/accounts/register", json=registration(password="correct horse battery"))

    user = (await db_session.scalars(select(UserModel))).one()
    assert user.password_hash.startswith("$argon2id$")
    assert "correct horse battery" not in user.password_hash


async def test_response_never_exposes_secrets(client: Client) -> None:
    response = await client.post("/api/accounts/register", json=registration())

    assert set(response.json()) == {"id", "email", "is_staff", "telegram_linked", "created_at"}


async def test_email_is_case_insensitive_and_unique(client: Client) -> None:
    await client.post("/api/accounts/register", json=registration(email="Masha@Example.com"))

    duplicate = await client.post("/api/accounts/register", json=registration(email=" masha@example.COM "))

    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "email_taken"


async def test_register_requires_age_confirmation(client: Client, db_session: AsyncSession) -> None:
    response = await client.post("/api/accounts/register", json=registration(age_confirmed=False))

    assert response.status_code == 422
    assert response.json()["code"] == "age_not_confirmed"
    assert (await db_session.scalars(select(UserModel))).all() == []


async def test_register_requires_consent(client: Client) -> None:
    response = await client.post("/api/accounts/register", json=registration(consent=False))

    assert response.status_code == 422
    assert response.json()["code"] == "consent_required"


async def test_register_rejects_short_password(client: Client) -> None:
    response = await client.post("/api/accounts/register", json=registration(password="short"))

    assert response.status_code == 422
    assert response.json()["code"] == "weak_password"


async def test_register_rejects_malformed_email(client: Client) -> None:
    for email in ("not-an-email", "a@b", "a b@example.com", "@example.com"):
        response = await client.post("/api/accounts/register", json=registration(email=email))

        assert response.status_code == 422, email
        assert response.json()["code"] == "invalid_email"


async def test_register_rejects_missing_fields(client: Client) -> None:
    response = await client.post("/api/accounts/register", json={"email": "masha@example.com"})

    assert response.status_code == 400


async def test_login_with_correct_password(client: Client) -> None:
    await client.post("/api/accounts/register", json=registration())
    client.cookies.clear()

    response = await client.post(
        "/api/accounts/login", json={"email": "MASHA@example.com", "password": "correct horse battery"}
    )

    assert response.status_code == 200
    assert response.json()["email"] == "masha@example.com"
    assert (await client.get("/api/accounts/me")).status_code == 200


async def test_login_gives_the_same_answer_for_wrong_password_and_unknown_email(client: Client) -> None:
    await client.post("/api/accounts/register", json=registration())
    client.cookies.clear()

    wrong_password = await client.post(
        "/api/accounts/login", json={"email": "masha@example.com", "password": "wrong password"}
    )
    unknown_email = await client.post(
        "/api/accounts/login", json={"email": "nobody@example.com", "password": "correct horse battery"}
    )
    malformed_email = await client.post("/api/accounts/login", json={"email": "nobody", "password": "whatever123"})

    for response in (wrong_password, unknown_email, malformed_email):
        assert response.status_code == 401
        assert response.json()["code"] == "invalid_credentials"
        assert "set-cookie" not in response.headers
    assert wrong_password.json() == unknown_email.json() == malformed_email.json()


async def test_me_requires_authentication(client: Client) -> None:
    assert (await client.get("/api/accounts/me")).status_code == 401


async def test_me_rejects_forged_token(client: Client) -> None:
    response = await client.get("/api/accounts/me", headers={"Authorization": "Bearer not.a.token"})

    assert response.status_code == 401


async def test_token_works_in_authorization_header(client: Client) -> None:
    registered = await client.post("/api/accounts/register", json=registration())
    token = registered.cookies[COOKIE]
    client.cookies.clear()

    response = await client.get("/api/accounts/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200


async def test_token_of_deleted_user_stops_working(client: Client, db_session: AsyncSession) -> None:
    await client.post("/api/accounts/register", json=registration())
    user = (await db_session.scalars(select(UserModel))).one()
    await db_session.delete(user)
    await db_session.commit()

    assert (await client.get("/api/accounts/me")).status_code == 401


async def test_logout_removes_the_session(client: Client) -> None:
    await client.post("/api/accounts/register", json=registration())

    response = await client.post("/api/accounts/logout")

    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    client.cookies.clear()
    assert (await client.get("/api/accounts/me")).status_code == 401
