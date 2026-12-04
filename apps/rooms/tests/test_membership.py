from datetime import timedelta

import pytest
from freezegun import freeze_time

from apps.accounts.tests.factories import UserFactory
from apps.core.exceptions import NotAMember
from apps.core.timeutils import now
from apps.rooms.models import RoomEvent, RoomMembership
from apps.rooms.services import membership
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db


def test_active_window_boundary_is_30_seconds():
    room = RoomFactory()
    with freeze_time(now()) as frozen:
        listener = MembershipFactory(room=room)
        RoomMembership.objects.filter(room=room).update(last_seen_at=now())
        frozen.tick(timedelta(seconds=30))
        assert membership.active_count(room.pk) == 2
        frozen.tick(timedelta(milliseconds=1))
        assert membership.active_count(room.pk) == 0
        membership.touch(listener)
        assert membership.active_count(room.pk) == 1


def test_heartbeat_writes_at_most_every_10_seconds():
    with freeze_time(now()) as frozen:
        m = MembershipFactory()
        assert membership.heartbeat(m) is False
        frozen.tick(timedelta(seconds=9))
        assert membership.heartbeat(m) is False
        frozen.tick(timedelta(seconds=2))
        assert membership.heartbeat(m) is True
        m.refresh_from_db()
        assert m.total_present_ms == 10_000


def test_join_is_idempotent_and_rejoin_clears_left_at():
    room = RoomFactory()
    user = UserFactory()
    membership.join(room, user)
    v1 = room.__class__.objects.get(pk=room.pk).state_version
    membership.join(room, user)
    assert room.__class__.objects.get(pk=room.pk).state_version == v1

    membership.leave(room, user)
    m = RoomMembership.objects.get(room=room, user=user)
    assert m.left_at is not None
    membership.join(room, user)
    m.refresh_from_db()
    assert m.left_at is None
    types = list(RoomEvent.objects.filter(room=room).values_list("type", flat=True))
    assert types.count("JOINED") >= 2 and "LEFT" in types


def test_host_leaving_does_not_end_room():
    room = RoomFactory()
    membership.leave(room, room.host)
    room.refresh_from_db()
    assert room.state != room.State.ENDED


def test_get_membership_raises_for_non_members():
    room = RoomFactory()
    with pytest.raises(NotAMember):
        membership.get_membership(room, UserFactory())
