import pytest

from apps.ai_dj import badges, lookahead, vectors, vibe
from apps.ai_dj.recap import compute_stats
from apps.ai_dj.vibe import parse_request
from apps.catalog.tests.factories import TrackFactory
from apps.queue_eng.models import QueueItem
from apps.queue_eng.services.enqueue import enqueue
from apps.rooms.models import ChatMessage, RoomEvent
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db


def chat_url(room, suffix=""):
    return f"/api/rooms/{room.code}/chat/{suffix}"


def say(client, room, body):
    return client.post(chat_url(room), {"body": body}, format="json")


def test_send_broadcasts_and_history_lists_oldest_first(auth_client):
    room = RoomFactory()
    guest = MembershipFactory(room=room).user
    version = room.state_version

    sent = say(auth_client(guest), room, "  hello \x07  everyone\n ")
    assert sent.status_code == 201
    assert sent.data["body"] == "hello everyone" and sent.data["vibe"] is None
    say(auth_client(room.host), room, "welcome!")

    room.refresh_from_db()
    assert room.state_version == version + 2
    event = RoomEvent.objects.filter(room=room, type="CHAT").first()
    assert event.payload["body"] == "hello everyone" and event.actor_id == guest.pk
    history = auth_client(guest).get(chat_url(room)).data["results"]
    assert [m["body"] for m in history] == ["hello everyone", "welcome!"]
    assert "email" not in history[0]


@pytest.mark.parametrize("body", ["   ", "x" * 281])
def test_empty_and_overlong_messages_are_rejected(auth_client, body):
    room = RoomFactory()
    response = say(auth_client(room.host), room, body)
    assert response.status_code == 400
    assert "body" in response.data["error"]["details"]
    assert not ChatMessage.objects.exists()


def test_authors_and_moderators_can_hide_listeners_cannot(auth_client):
    room = RoomFactory()
    alice = MembershipFactory(room=room).user
    bob = MembershipFactory(room=room).user
    co_dj = MembershipFactory(room=room, role="CO_DJ").user
    first = say(auth_client(alice), room, "first").data["id"]
    second = say(auth_client(alice), room, "second").data["id"]

    denied = auth_client(bob).delete(chat_url(room, f"{first}/"))
    assert denied.status_code == 403 and denied.data["error"]["code"] == "FORBIDDEN_ROLE"
    assert auth_client(alice).delete(chat_url(room, f"{first}/")).status_code == 204
    assert auth_client(co_dj).delete(chat_url(room, f"{second}/")).status_code == 204
    assert auth_client(co_dj).delete(chat_url(room, "999999/")).status_code == 404

    assert auth_client(bob).get(chat_url(room)).data["results"] == []
    hidden = RoomEvent.objects.filter(room=room, type="CHAT_HIDDEN")
    assert sorted(e.payload["message_id"] for e in hidden) == [first, second]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("@dj more punjabi party", {"languages": ["punjabi"], "moods": ["party"], "energy": 0}),
        ("@DJ: slow it down please", {"languages": [], "moods": [], "energy": -1}),
        ("hey /dj play some hype", {"languages": [], "moods": [], "energy": 1}),
        ("I love this song", None),
        ("@dj qwzx", {}),
    ],
)
def test_parse_request(text, expected):
    vibe = parse_request(text)
    if expected is None or expected == {}:
        assert vibe == expected
    else:
        assert {k: vibe[k] for k in expected} == expected


def test_dj_request_replaces_the_waiting_ai_pick_and_steers_the_target(auth_client):
    for _ in range(12):
        TrackFactory(language="malayalam", genre="lofi", mood_tags="chill")
        TrackFactory(language="punjabi", genre="pop", mood_tags="party,energetic")
    room = RoomFactory()
    guest = MembershipFactory(room=room).user
    enqueue(
        room,
        guest,
        [TrackFactory(language="malayalam", genre="lofi", mood_tags="chill").pk],
        bulk=False,
    )
    before = vectors.target_vector(room)
    waiting = QueueItem.objects.get(room=room, is_ai_pick=True, status="QUEUED")

    sent = say(auth_client(guest), room, "@dj more punjabi party").data
    assert sent["vibe"]["languages"] == ["punjabi"] and sent["vibe_text"] == "punjabi, party"

    waiting.refresh_from_db()
    assert waiting.status == "REMOVED"
    fresh = QueueItem.objects.get(room=room, is_ai_pick=True, status="QUEUED")
    assert fresh.track.language == "punjabi"
    room.refresh_from_db()
    punjabi = vectors.build(None, None, ["party"], None, "punjabi")
    assert float(vectors.target_vector(room) @ punjabi) > float(before @ punjabi)


def test_request_pulls_matching_tracks_in_the_background(auth_client, monkeypatch):
    spawned = []
    monkeypatch.setattr(lookahead, "spawn", lambda fn, *args: spawned.append((fn, args)))
    room = RoomFactory()
    say(auth_client(room.host), room, "@dj punjabi party please")
    say(auth_client(room.host), room, "just chatting")
    assert spawned == [
        (lookahead._refill_then_repick, (room.pk, ["punjabi party", "punjabi", "party"]))
    ]


def test_hidden_request_stops_steering(auth_client):
    room = RoomFactory()
    sent = say(auth_client(room.host), room, "@dj more tamil").data
    room.refresh_from_db()
    assert vibe.active(room)["languages"] == ["tamil"]
    auth_client(room.host).delete(chat_url(room, f"{sent['id']}/"))
    room.refresh_from_db()
    assert vibe.active(room)["languages"] == [] and room.dj_requests == []


def test_voted_ai_pick_is_kept_on_refresh():
    for _ in range(5):
        TrackFactory(language="malayalam")
    room = RoomFactory()
    user = MembershipFactory(room=room).user
    enqueue(room, user, [TrackFactory().pk], bulk=False)
    pick = QueueItem.objects.get(room=room, is_ai_pick=True, status="QUEUED")
    QueueItem.objects.filter(pk=pick.pk).update(vote_score=1)
    assert lookahead.refresh_pending_pick(room.pk) is None
    pick.refresh_from_db()
    assert pick.status == "QUEUED"


def test_recap_counts_messages_and_dj_requests(auth_client):
    room = RoomFactory()
    talker = MembershipFactory(room=room).user
    whisperer = MembershipFactory(room=room).user
    for text in ("hi", "this slaps", "lol"):
        say(auth_client(talker), room, text)
    say(auth_client(whisperer), room, "@dj chill lofi")

    users = compute_stats(room)["users"]
    assert (users[talker.pk]["messages_sent"], users[talker.pk]["vibe_requests"]) == (3, 0)
    assert users[whisperer.pk]["vibe_requests"] == 1
    awarded = {b["user_id"]: b["badge"] for b in badges.assign(users)}
    assert awarded[whisperer.pk] == "DJ_WHISPERER"
    assert awarded[talker.pk] == "VOICE"
