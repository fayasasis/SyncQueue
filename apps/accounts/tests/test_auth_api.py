import pytest
from rest_framework import status

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory

REGISTER_URL = "/api/auth/register/"
LOGIN_URL = "/api/auth/login/"
CSRF_URL = "/api/auth/csrf/"


def csrf_token(client):
    response = client.get(CSRF_URL)
    assert response.status_code == status.HTTP_200_OK
    return response.cookies["csrftoken"].value


@pytest.mark.django_db
def test_register_creates_user_and_session(csrf_client):
    token = csrf_token(csrf_client)

    response = csrf_client.post(
        REGISTER_URL,
        {
            "username": "new_listener",
            "email": "New.Listener@example.com",
            "password": "StrongPassword!93",
        },
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["user"]["display_name"] == "new_listener"
    assert response.data["user"]["email"] == "new.listener@example.com"
    assert response.cookies["sessionid"].value
    assert User.objects.get(username="new_listener").check_password("StrongPassword!93")


@pytest.mark.django_db
@pytest.mark.parametrize("identifier", ["listener", "listener@example.com"])
def test_login_accepts_username_or_email(csrf_client, user, identifier):
    token = csrf_token(csrf_client)

    response = csrf_client.post(
        LOGIN_URL,
        {"username_or_email": identifier, "password": "StrongPassword!93"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["user"]["id"] == user.id
    assert response.cookies["sessionid"].value


@pytest.mark.django_db
def test_login_returns_generic_validation_error_for_wrong_password(csrf_client, user):
    token = csrf_token(csrf_client)

    response = csrf_client.post(
        LOGIN_URL,
        {"username_or_email": user.username, "password": "incorrect"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["code"] == "VALIDATION_ERROR"
    assert (
        "Invalid username/email or password."
        in response.data["error"]["details"]["non_field_errors"]
    )


@pytest.mark.django_db
def test_register_rejects_case_insensitive_duplicate_email(csrf_client, user):
    token = csrf_token(csrf_client)

    response = csrf_client.post(
        REGISTER_URL,
        {
            "username": "another_user",
            "email": user.email.upper(),
            "password": "StrongPassword!93",
        },
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["code"] == "VALIDATION_ERROR"
    assert "email" in response.data["error"]["details"]


@pytest.mark.django_db
def test_me_requires_authentication(api_client):
    response = api_client.get("/api/auth/me/")

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.data["error"]["code"] == "NOT_AUTHENTICATED"


@pytest.mark.django_db
def test_logout_invalidates_session(api_client, user):
    api_client.force_login(user)
    assert api_client.get("/api/auth/me/").status_code == status.HTTP_200_OK

    response = api_client.post("/api/auth/logout/")

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert api_client.get("/api/auth/me/").status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_authenticated_post_without_csrf_token_is_rejected(csrf_client, user):
    csrf_client.force_login(user)

    response = csrf_client.post("/api/auth/logout/")

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_profile_patch_only_changes_allowed_fields(api_client, user):
    api_client.force_login(user)

    response = api_client.patch(
        "/api/auth/me/",
        {"display_name": "New Name", "avatar_color": "#a1B2c3"},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["display_name"] == "New Name"
    assert response.data["avatar_color"] == "#a1B2c3"
    assert response.data["email"] == user.email


@pytest.mark.django_db
def test_profile_patch_rejects_unknown_fields(api_client, user):
    api_client.force_login(user)

    response = api_client.patch(
        "/api/auth/me/",
        {"email": "changed@example.com"},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.django_db
def test_register_requires_csrf_token(csrf_client):
    response = csrf_client.post(
        REGISTER_URL,
        {
            "username": "new_listener",
            "email": "new@example.com",
            "password": "StrongPassword!93",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()["error"]["code"] == "CSRF_FAILED"


@pytest.mark.django_db
def test_user_factory_produces_unique_users(db):
    first = UserFactory()
    second = UserFactory()

    assert first.pk != second.pk
    assert first.email != second.email
