from datetime import timedelta

import pytest
from django.core.management import call_command
from freezegun import freeze_time

from apps.ai_dj.management.commands.finalize_recaps import finalize
from apps.ai_dj.models import SessionRecap
from apps.core.timeutils import now
from apps.rooms.management.commands.sweep_rooms import sweep
from apps.rooms.models import Room, RoomMembership
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db


def test_abandoned_rooms_end_with_final_recap():
    with freeze_time(now() - timedelta(hours=1)):
        old = RoomFactory()
    live = RoomFactory()
    result = sweep()
    assert result["ended"] == 1
    assert Room.objects.get(pk=old.pk).state == Room.State.ENDED
    assert Room.objects.get(pk=live.pk).state != Room.State.ENDED
    assert SessionRecap.objects.get(room=old).is_final


def test_idle_host_hands_off_to_co_dj_then_longest_present():
    room = RoomFactory()
    co_dj = MembershipFactory(room=room, role="CO_DJ")
    listener = MembershipFactory(room=room, total_present_ms=999_999)
    RoomMembership.objects.filter(room=room, user=room.host).update(
        last_seen_at=now() - timedelta(minutes=11)
    )
    assert sweep()["host_transfers"] == 1
    room.refresh_from_db()
    assert room.host_id == co_dj.user_id
    roles = dict(RoomMembership.objects.filter(room=room).values_list("user_id", "role"))
    assert roles[co_dj.user_id] == "HOST" and roles[listener.user_id] == "LISTENER"


def test_lazy_host_transfer_on_state_poll(auth_client):
    room = RoomFactory()
    listener = MembershipFactory(room=room)
    RoomMembership.objects.filter(room=room, user=room.host).update(
        last_seen_at=now() - timedelta(minutes=11)
    )
    auth_client(listener.user).get(f"/api/rooms/{room.code}/state/")
    assert Room.objects.get(pk=room.pk).host_id == listener.user_id


def test_finalize_recaps_command(capsys):
    room = RoomFactory(state=Room.State.ENDED, ended_at=now())
    assert finalize() == 1
    assert SessionRecap.objects.get(room=room).is_final
    call_command("finalize_recaps")
    assert "finalized=0" in capsys.readouterr().out
