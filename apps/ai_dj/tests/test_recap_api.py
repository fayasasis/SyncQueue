from datetime import timedelta

import pytest
from freezegun import freeze_time

from apps.accounts.tests.factories import UserFactory
from apps.ai_dj.models import SessionRecap
from apps.catalog.tests.factories import TrackFactory
from apps.core.timeutils import now
from apps.queue_eng.models import QueueItem
from apps.rooms.models import RoomMembership
from apps.rooms.services.advance import advance
from apps.rooms.services.lifecycle import end_room
from apps.rooms.services.membership import leave
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def session():
    room = RoomFactory(auto_dj_enabled=False)
    member = MembershipFactory(room=room)
    for _ in range(3):
        QueueItem.objects.create(room=room, track=TrackFactory(), added_by=member.user)
    advance(room.pk, None, "COMPLETED")
    advance(room.pk, room.__class__.objects.get(pk=room.pk).current_queue_item_id, "COMPLETED")
    return room, member


def recap(client, room):
    return client.get(f"/api/rooms/{room.code}/recap/")


def test_live_recap_cached_per_version_and_regenerated_after_60s(auth_client, session):
    room, member = session
    client = auth_client(member.user)
    first = recap(client, room).data
    assert first["is_final"] is False and first["stale"] is False
    assert {b["user_id"] for b in first["badges"]} == {room.host_id, member.user_id}
    generated = SessionRecap.objects.get(room=room).generated_at

    assert recap(client, room).data["generated_at_ms"] == first["generated_at_ms"]
    advance(room.pk, room.__class__.objects.get(pk=room.pk).current_queue_item_id, "COMPLETED")
    assert recap(client, room).data["stale"] is True
    with freeze_time(now() + timedelta(seconds=61)):
        fresh = recap(client, room).data
    assert fresh["stale"] is False
    assert SessionRecap.objects.get(room=room).generated_at > generated


def test_final_recap_frozen_and_visible_to_past_members(auth_client, session):
    room, member = session
    leave(room, member.user)
    end_room(room, room.host)
    final = SessionRecap.objects.get(room=room)
    assert final.is_final
    data = recap(auth_client(member.user), room).data
    assert data["is_final"] and data["my_badge"]["user_id"] == member.user_id
    assert data["generated_at_ms"] == recap(auth_client(room.host), room).data["generated_at_ms"]
    assert recap(auth_client(UserFactory()), room).data["error"]["code"] == "NOT_A_MEMBER"


def test_live_room_requires_current_membership(auth_client, session):
    room, member = session
    leave(room, member.user)
    assert recap(auth_client(member.user), room).status_code == 403


def test_session_history(auth_client, session):
    room, member = session
    end_room(room, room.host)
    data = auth_client(member.user).get("/api/auth/me/sessions/").data
    (row,) = data["results"]
    assert row["room_code"] == room.code and row["recap_available"] is True
    assert row["my_badge"]["user_id"] == member.user_id and row["role"] == "LISTENER"
    assert data["next_page"] is None
    assert RoomMembership.objects.filter(user=member.user).count() == 1
