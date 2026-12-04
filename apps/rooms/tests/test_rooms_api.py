import pytest
from rest_framework import status

from apps.accounts.tests.factories import UserFactory
from apps.rooms.models import Room, RoomEvent, RoomMembership
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db


def test_full_room_journey(auth_client):
    host, guest = UserFactory(), UserFactory()
    host_c, guest_c = auth_client(host), auth_client(guest)

    created = host_c.post(
        "/api/rooms/",
        {"name": "Hostel 4B", "is_public": True, "timezone": "Asia/Kolkata"},
        format="json",
    )
    assert created.status_code == status.HTTP_201_CREATED
    code = created.data["code"]
    assert created.data["display_code"] == f"{code[:3]}-{code[3:]}"
    assert created.data["my_role"] == "HOST"

    lower_dashed = f"{code[:3].lower()}-{code[3:]}"
    joined = guest_c.post(f"/api/rooms/{lower_dashed}/join/")
    assert joined.status_code == status.HTTP_200_OK
    assert joined.data["my_role"] == "LISTENER"

    promoted = host_c.patch(
        f"/api/rooms/{code}/members/{guest.pk}/role/", {"role": "CO_DJ"}, format="json"
    )
    assert promoted.status_code == status.HTTP_200_OK and promoted.data["role"] == "CO_DJ"

    changed = host_c.patch(
        f"/api/rooms/{code}/settings/", {"skip_threshold_pct": 75}, format="json"
    )
    assert changed.data["settings"]["skip_threshold_pct"] == 75

    members = guest_c.get(f"/api/rooms/{code}/members/").data["results"]
    assert {m["role"] for m in members} == {"HOST", "CO_DJ"}

    ended = host_c.post(f"/api/rooms/{code}/end/")
    assert ended.data["state"] == "ENDED"

    again = UserFactory()
    rejoin = auth_client(again).post(f"/api/rooms/{code}/join/")
    assert rejoin.status_code == status.HTTP_409_CONFLICT
    assert rejoin.data["error"]["code"] == "ROOM_ENDED"

    events = guest_c.get(f"/api/rooms/{code}/events/?after_id=0").data["results"]
    types = [e["type"] for e in events]
    assert types[0] == "JOINED"
    assert {"ROLE_CHANGED", "SETTINGS_CHANGED", "ROOM_ENDED"} <= set(types)
    assert [e["id"] for e in events] == sorted(e["id"] for e in events)


def test_create_validates_ranges_and_timezone(auth_client):
    client = auth_client(UserFactory())
    bad = client.post(
        "/api/rooms/",
        {"name": "x", "skip_threshold_pct": 0, "max_tracks_per_user": 51, "timezone": "Mars/Base"},
        format="json",
    )
    assert bad.status_code == status.HTTP_400_BAD_REQUEST
    assert set(bad.data["error"]["details"]) == {
        "skip_threshold_pct",
        "max_tracks_per_user",
        "timezone",
    }


def test_host_transfer_demotes_previous_host_to_co_dj(auth_client):
    room = RoomFactory()
    target = MembershipFactory(room=room)
    res = auth_client(room.host).patch(
        f"/api/rooms/{room.code}/members/{target.user_id}/role/", {"role": "HOST"}, format="json"
    )
    assert res.status_code == status.HTTP_200_OK
    room.refresh_from_db()
    assert room.host_id == target.user_id
    roles = dict(RoomMembership.objects.filter(room=room).values_list("user_id", "role"))
    assert roles == {target.user_id: "HOST", room.memberships.get(role="CO_DJ").user_id: "CO_DJ"}


def test_host_cannot_demote_self(auth_client):
    room = RoomFactory()
    res = auth_client(room.host).patch(
        f"/api/rooms/{room.code}/members/{room.host_id}/role/", {"role": "LISTENER"}, format="json"
    )
    assert res.status_code == status.HTTP_400_BAD_REQUEST


def test_lobby_lists_public_active_rooms_only(auth_client):
    visible = RoomFactory(is_public=True)
    RoomFactory(is_public=False)
    RoomFactory(is_public=True, state=Room.State.ENDED)
    data = auth_client(UserFactory()).get("/api/rooms/?scope=public").data["results"]
    assert [r["code"] for r in data] == [visible.code]
    assert data[0]["active_count"] == 1


def test_mine_lists_my_rooms_with_role(auth_client):
    m = MembershipFactory()
    data = auth_client(m.user).get("/api/rooms/?scope=mine").data["results"]
    assert [(r["code"], r["my_role"]) for r in data] == [(m.room.code, "LISTENER")]


def test_leave_emits_event_and_bumps_version(auth_client):
    m = MembershipFactory()
    before = Room.objects.get(pk=m.room_id).state_version
    res = auth_client(m.user).post(f"/api/rooms/{m.room.code}/leave/")
    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert Room.objects.get(pk=m.room_id).state_version == before + 1
    assert RoomEvent.objects.filter(room=m.room, type="LEFT").exists()


def test_unknown_room_is_404(auth_client):
    res = auth_client(UserFactory()).get("/api/rooms/ZZZ999/")
    assert res.status_code == status.HTTP_404_NOT_FOUND
    assert res.data["error"]["code"] == "NOT_FOUND"
