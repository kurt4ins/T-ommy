"""The application as a whole: health, API description, background queue."""

import json
from pathlib import Path

from litestar import Litestar
from litestar.testing import AsyncTestClient

from tnavigator.worker import ping

type Client = AsyncTestClient[Litestar]

COMMITTED_OPENAPI = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"


async def test_health_checks_the_database(client: Client) -> None:
    response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_openapi_describes_the_accounts_api(client: Client) -> None:
    response = await client.get("/schema/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert {"/api/accounts/register", "/api/accounts/login", "/api/accounts/me"} <= set(paths)


async def test_committed_openapi_file_is_up_to_date(app: Litestar) -> None:
    """The frontend generates its types from docs/api/openapi.json. Refresh it with `make openapi`."""
    assert json.loads(COMMITTED_OPENAPI.read_text()) == app.openapi_schema.to_schema()


async def test_unknown_route_is_not_found_rather_than_unauthorized_for_signed_in_user(client: Client) -> None:
    await client.post(
        "/api/accounts/register",
        json={
            "email": "masha@example.com",
            "password": "correct horse battery",
            "age_confirmed": True,
            "consent": True,
        },
    )

    assert (await client.get("/api/nothing-here")).status_code == 404


async def test_background_task_runs_through_the_broker(client: Client) -> None:
    task = await ping.kiq()
    result = await task.wait_result(timeout=5)

    assert result.return_value == "pong"
