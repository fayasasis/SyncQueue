from collections.abc import Callable

import pytest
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
