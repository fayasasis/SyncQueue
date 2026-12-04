from unittest import mock

import pytest
from django.db import OperationalError, transaction

from apps.core.db import retry_on_deadlock
from apps.core.exceptions import RoomEnded
from apps.core.tests.utils import run_concurrently
from apps.rooms.models import Room
from apps.rooms.services.events import bump
from apps.rooms.services.locking import lock_room
from apps.rooms.tests.factories import RoomFactory


@pytest.mark.django_db(transaction=True)
def test_concurrent_bumps_are_never_lost():
    room = RoomFactory()

    def worker(_):
        for _ in range(50):
            with transaction.atomic():
                bump(lock_room(room.pk))

    results = run_concurrently(worker, 2)

    assert not [r for r in results if isinstance(r, Exception)]
    room.refresh_from_db()
    assert room.state_version == 100


@pytest.mark.django_db
def test_lock_room_rejects_ended_rooms():
    room = RoomFactory(state=Room.State.ENDED)
    with pytest.raises(RoomEnded), transaction.atomic():
        lock_room(room.pk)


def test_retry_on_deadlock_retries_once_then_succeeds():
    calls = mock.Mock(side_effect=[OperationalError(1213, "Deadlock"), "ok"])
    wrapped = retry_on_deadlock(calls)
    with mock.patch("apps.core.db.time.sleep"):
        assert wrapped() == "ok"
    assert calls.call_count == 2


def test_retry_on_deadlock_reraises_other_errors_and_second_deadlock():
    other = retry_on_deadlock(mock.Mock(side_effect=OperationalError(2006, "gone")))
    with pytest.raises(OperationalError):
        other()

    twice = mock.Mock(side_effect=OperationalError(1213, "Deadlock"))
    with mock.patch("apps.core.db.time.sleep"), pytest.raises(OperationalError):
        retry_on_deadlock(twice)()
    assert twice.call_count == 2
