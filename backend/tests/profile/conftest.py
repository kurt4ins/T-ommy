import pytest

from tests.profile.fakes import FakeCatalog


@pytest.fixture
def fake_catalog(monkeypatch: pytest.MonkeyPatch) -> FakeCatalog:
    fake = FakeCatalog()
    fake.install(monkeypatch)
    return fake
