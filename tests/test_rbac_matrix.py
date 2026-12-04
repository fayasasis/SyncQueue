"""Every room endpoint x role, proven server-side (FR-7.1, §7.11, NFR-9)."""

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.catalog.search import cache
from apps.catalog.tests.factories import TrackFactory
from apps.queue_eng.models import QueueItem, RoomSharedCrate
from apps.rooms.models import Room
from apps.rooms.services.advance import advance
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db
ROLES = ("NON_MEMBER", "LISTENER", "CO_DJ", "HOST")


@dataclass
class Ctx:
    room: Room
    users: dict
    other_item: QueueItem  # queued by someone else (not the caller)
    playing: QueueItem
    crate: RoomSharedCrate
    fresh_track: int


def build() -> Ctx:
    room = RoomFactory(auto_dj_enabled=False)
    owner = MembershipFactory(room=room).user  # owns other_item; never the caller
    users = {
        "HOST": room.host,
        "CO_DJ": MembershipFactory(room=room, role="CO_DJ").user,
        "LISTENER": MembershipFactory(room=room).user,
        "NON_MEMBER": UserFactory(),
    }
    playing = QueueItem.objects.create(room=room, track=TrackFactory(), added_by=owner)
    advance(room.pk, None, "COMPLETED")
    other = QueueItem.objects.create(room=room, track=TrackFactory(), added_by=owner)
    sc = cache.put(
        "rbac",
        parsed_json={},
        display_title="Crate",
        intent="ENTITY",
        layer="L2",
        track_ids=[TrackFactory().pk],
        sample_query="rbac",
    )
    crate = RoomSharedCrate.objects.create(
        room=room, search_cache=sc, title="Crate", last_shared_at=timezone.now()
    )
    playing.refresh_from_db()
    return Ctx(room, users, other, playing, crate, TrackFactory().pk)


@dataclass
class Case:
    name: str
    method: str
    url: Callable[[Ctx], str]
    body: Callable[[Ctx], dict | None]
    expected: tuple[int, int, int, int]  # NON_MEMBER, LISTENER, CO_DJ, HOST


def code(c):
    return c.room.code


MATRIX = [
    Case(
        "room detail",
        "get",
        lambda c: f"/api/rooms/{code(c)}/",
        lambda c: None,
        (200, 200, 200, 200),
    ),
    Case(
        "state",
        "get",
        lambda c: f"/api/rooms/{code(c)}/state/",
        lambda c: None,
        (403, 200, 200, 200),
    ),
    Case(
        "members",
        "get",
        lambda c: f"/api/rooms/{code(c)}/members/",
        lambda c: None,
        (403, 200, 200, 200),
    ),
    Case(
        "events",
        "get",
        lambda c: f"/api/rooms/{code(c)}/events/",
        lambda c: None,
        (403, 200, 200, 200),
    ),
    Case(
        "crates",
        "get",
        lambda c: f"/api/rooms/{code(c)}/crates/",
        lambda c: None,
        (403, 200, 200, 200),
    ),
    Case(
        "crate detail",
        "get",
        lambda c: f"/api/rooms/{code(c)}/crates/{c.crate.pk}/",
        lambda c: None,
        (403, 200, 200, 200),
    ),
    Case(
        "recap",
        "get",
        lambda c: f"/api/rooms/{code(c)}/recap/",
        lambda c: None,
        (403, 200, 200, 200),
    ),
    Case(
        "enqueue",
        "post",
        lambda c: f"/api/rooms/{code(c)}/queue/",
        lambda c: {"track_id": c.fresh_track},
        (403, 201, 201, 201),
    ),
    Case(
        "vote",
        "post",
        lambda c: f"/api/queue-items/{c.other_item.pk}/vote/",
        lambda c: {"value": 1},
        (403, 200, 200, 200),
    ),
    Case(
        "skip vote",
        "post",
        lambda c: f"/api/rooms/{code(c)}/skip-vote/",
        lambda c: {"queue_item_id": c.playing.pk},
        (403, 200, 200, 200),
    ),
    Case(
        "react",
        "post",
        lambda c: f"/api/rooms/{code(c)}/reactions/",
        lambda c: {"queue_item_id": c.playing.pk, "emoji": "FIRE"},
        (403, 200, 200, 200),
    ),
    Case(
        "chat history",
        "get",
        lambda c: f"/api/rooms/{code(c)}/chat/",
        lambda c: None,
        (403, 200, 200, 200),
    ),
    Case(
        "chat send",
        "post",
        lambda c: f"/api/rooms/{code(c)}/chat/",
        lambda c: {"body": "hello"},
        (403, 201, 201, 201),
    ),
    Case(
        "pin",
        "post",
        lambda c: f"/api/queue-items/{c.other_item.pk}/pin/",
        lambda c: None,
        (403, 403, 200, 200),
    ),
    Case(
        "remove others' item",
        "delete",
        lambda c: f"/api/queue-items/{c.other_item.pk}/",
        lambda c: None,
        (403, 403, 204, 204),
    ),
    Case(
        "delete crate",
        "delete",
        lambda c: f"/api/rooms/{code(c)}/crates/{c.crate.pk}/",
        lambda c: None,
        (403, 403, 204, 204),
    ),
    Case(
        "playback",
        "post",
        lambda c: f"/api/rooms/{code(c)}/playback/",
        lambda c: {"action": "pause"},
        (403, 403, 403, 200),
    ),
    Case(
        "settings",
        "patch",
        lambda c: f"/api/rooms/{code(c)}/settings/",
        lambda c: {"skip_threshold_pct": 50},
        (403, 403, 403, 200),
    ),
    Case(
        "role",
        "patch",
        lambda c: f"/api/rooms/{code(c)}/members/{c.users['LISTENER'].pk}/role/",
        lambda c: {"role": "CO_DJ"},
        (403, 403, 403, 200),
    ),
    Case(
        "end", "post", lambda c: f"/api/rooms/{code(c)}/end/", lambda c: None, (403, 403, 403, 200)
    ),
    Case(
        "leave",
        "post",
        lambda c: f"/api/rooms/{code(c)}/leave/",
        lambda c: None,
        (403, 204, 204, 204),
    ),
    Case(
        "search in room",
        "post",
        lambda c: "/api/catalog/search/",
        lambda c: {"q": "zzqx", "room_code": code(c)},
        (403, 200, 200, 200),
    ),
]


@pytest.mark.parametrize("role_index,role", list(enumerate(ROLES)))
@pytest.mark.parametrize("case", MATRIX, ids=[c.name for c in MATRIX])
def test_rbac_matrix(auth_client, monkeypatch, case, role_index, role):
    from apps.catalog import hydrator

    monkeypatch.setattr(hydrator, "enabled_providers", lambda: [])
    ctx = build()
    client = auth_client(ctx.users[role])
    response = getattr(client, case.method)(case.url(ctx), case.body(ctx), format="json")
    expected = case.expected[role_index]
    assert response.status_code == expected, (
        case.name,
        role,
        response.status_code,
        getattr(response, "data", None),
    )
    if expected == 403:
        expected_code = "NOT_A_MEMBER" if role == "NON_MEMBER" else "FORBIDDEN_ROLE"
        assert response.data["error"]["code"] == expected_code


def test_anonymous_is_401_everywhere(api_client):
    ctx = build()
    for case in MATRIX:
        response = getattr(api_client, case.method)(case.url(ctx), case.body(ctx), format="json")
        assert response.status_code == 401, case.name
        assert response.data["error"]["code"] == "NOT_AUTHENTICATED"
