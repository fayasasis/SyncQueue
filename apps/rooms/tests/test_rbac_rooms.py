import pytest

from apps.accounts.tests.factories import UserFactory
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db

CASES = [
    ("NON_MEMBER", "members", "get", 403, "NOT_A_MEMBER"),
    ("NON_MEMBER", "events", "get", 403, "NOT_A_MEMBER"),
    ("NON_MEMBER", "leave", "post", 403, "NOT_A_MEMBER"),
    ("NON_MEMBER", "settings", "patch", 403, "NOT_A_MEMBER"),
    ("LISTENER", "members", "get", 200, None),
    ("LISTENER", "events", "get", 200, None),
    ("LISTENER", "settings", "patch", 403, "FORBIDDEN_ROLE"),
    ("LISTENER", "end", "post", 403, "FORBIDDEN_ROLE"),
    ("LISTENER", "role", "patch", 403, "FORBIDDEN_ROLE"),
    ("CO_DJ", "settings", "patch", 403, "FORBIDDEN_ROLE"),
    ("CO_DJ", "end", "post", 403, "FORBIDDEN_ROLE"),
    ("CO_DJ", "role", "patch", 403, "FORBIDDEN_ROLE"),
    ("HOST", "settings", "patch", 200, None),
    ("HOST", "role", "patch", 200, None),
    ("HOST", "end", "post", 200, None),
]


@pytest.mark.parametrize("role,endpoint,method,expected,code", CASES)
def test_room_rbac_matrix(auth_client, role, endpoint, method, expected, code):
    room = RoomFactory()
    other = MembershipFactory(room=room)
    if role == "HOST":
        user = room.host
    elif role == "NON_MEMBER":
        user = UserFactory()
    else:
        user = MembershipFactory(room=room, role=role).user

    url = {
        "role": f"/api/rooms/{room.code}/members/{other.user_id}/role/",
    }.get(endpoint, f"/api/rooms/{room.code}/{endpoint}/")
    body = {"settings": {"name": "Renamed"}, "role": {"role": "CO_DJ"}}.get(endpoint)

    response = getattr(auth_client(user), method)(url, body, format="json")

    assert response.status_code == expected, response.data
    if code:
        assert response.data["error"]["code"] == code


def test_anonymous_requests_are_401(api_client):
    room = RoomFactory()
    res = api_client.get(f"/api/rooms/{room.code}/members/")
    assert res.status_code == 401
    assert res.data["error"]["code"] == "NOT_AUTHENTICATED"


def test_mutations_on_ended_room_return_409(auth_client):
    room = RoomFactory(state="ENDED")
    res = auth_client(room.host).patch(
        f"/api/rooms/{room.code}/settings/", {"name": "x"}, format="json"
    )
    assert res.status_code == 409
    assert res.data["error"]["code"] == "ROOM_ENDED"
