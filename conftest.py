from collections.abc import Callable

import pytest
from requests.adapters import HTTPAdapter
from rest_framework.test import APIClient

from apps.accounts.models import User


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def csrf_client() -> APIClient:
    return APIClient(enforce_csrf_checks=True)


@pytest.fixture
def user(db) -> User:
    return User.objects.create_user(
        username="listener",
        email="listener@example.com",
        password="StrongPassword!93",
    )


@pytest.fixture
def auth_client() -> Callable[[User], APIClient]:
    def make_client(user: User) -> APIClient:
        client = APIClient()
        client.force_login(user)
        return client

    return make_client


@pytest.fixture
def settings_syncq(settings):
    def apply(**overrides):
        settings.SYNCQ = {**settings.SYNCQ, **overrides}

    return apply


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Tests never reach real upstreams; ``responses`` mocks still take precedence."""

    def blocked(self, request, *args, **kwargs):
        raise RuntimeError(f"Network access in tests is blocked: {request.url}")

    monkeypatch.setattr(HTTPAdapter, "send", blocked)


@pytest.fixture(autouse=True)
def _no_background_threads(monkeypatch):
    """Auto-DJ refills and YouTube lookups never spawn threads in tests; opt in per test."""
    from apps.ai_dj import lookahead

    monkeypatch.setattr(lookahead, "spawn", lambda fn, *args: None)
