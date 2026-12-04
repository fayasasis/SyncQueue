import pytest

from apps.catalog.tests.factories import TrackFactory
from apps.queue_eng.models import QueueItem
from apps.rooms.tests.factories import MembershipFactory, RoomFactory


@pytest.fixture
def room(db):
    return RoomFactory()


@pytest.fixture
def listener(room):
    return MembershipFactory(room=room).user


@pytest.fixture
def co_dj(room):
    return MembershipFactory(room=room, role="CO_DJ").user


@pytest.fixture
def tracks(db):
    def make(n, **kw):
        return [TrackFactory(**kw) for _ in range(n)]

    return make


@pytest.fixture
def queued(room):
    def make(track, by=None, **kw):
        return QueueItem.objects.create(room=room, track=track, added_by=by, **kw)

    return make
