"""Security headers, CSP, throttles, privacy and input bounds (§10)."""

import json

import pytest
from django.core.cache import cache as django_cache

from apps.accounts.tests.factories import UserFactory
from apps.catalog.tests.factories import TrackFactory
from apps.queue_eng.models import QueueItem
from apps.rooms.services import snapshot
from apps.rooms.services.advance import advance
from apps.rooms.tests.factories import MembershipFactory, RoomFactory

pytestmark = pytest.mark.django_db


def csp(response) -> dict[str, str]:
    return {
        part.split(" ", 1)[0]: part.split(" ", 1)[1]
        for part in response["Content-Security-Policy"].split("; ")
    }


def test_pages_and_api_carry_security_headers(client):
    for url in ("/", "/healthz/", "/api/auth/csrf/"):
        res = client.get(url)
        assert res["X-Content-Type-Options"] == "nosniff"
        assert res["Referrer-Policy"] == "same-origin"
        assert res["X-Frame-Options"] == "DENY"
        assert "camera=()" in res["Permissions-Policy"]
        policy = csp(res)
        assert policy["default-src"] == "'self'" and policy["object-src"] == "'none'"
        assert policy["frame-ancestors"] == "'none'"


def test_csp_uses_exact_provider_hosts_and_no_wildcards(client):
    policy = csp(client.get("/"))
    assert "https://api.audius.co" in policy["media-src"]
    assert "*" not in " ".join(policy.values())
    assert "'unsafe-inline'" not in " ".join(policy.values())
    assert policy["img-src"] == "'self' data: blob:"
    assert policy["frame-src"] == "'none'"


def test_youtube_hosts_only_when_enabled(client, settings_syncq):
    settings_syncq(YOUTUBE_ENABLED=True)
    policy = csp(client.get("/"))
    assert policy["frame-src"] == "https://www.youtube.com"
    assert "https://www.youtube.com" in policy["script-src"]


def test_swagger_gets_relaxed_policy_only_on_docs(client):
    docs = client.get("/api/docs/")
    assert "cdn.jsdelivr.net" in docs["Content-Security-Policy"]
    assert "cdn.jsdelivr.net" not in client.get("/")["Content-Security-Policy"]


THROTTLED = [
    ("suggest", "get", "/api/catalog/suggest/?q=lo", None),
    ("search", "post", "/api/catalog/search/", {"q": "x"}),
    ("create_room", "post", "/api/rooms/", {"name": "r"}),
]


@pytest.mark.parametrize("scope,method,url,body", THROTTLED)
def test_throttle_scopes_return_429_envelope(
    auth_client, settings, monkeypatch, scope, method, url, body
):
    from apps.catalog import hydrator

    monkeypatch.setattr(hydrator, "enabled_providers", lambda: [])
    settings.REST_FRAMEWORK = {
        **settings.REST_FRAMEWORK,
        "DEFAULT_THROTTLE_RATES": {
            **settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],
            scope: "1/min",
        },
    }
    from rest_framework.throttling import ScopedRateThrottle

    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    )
    django_cache.clear()
    client = auth_client(UserFactory())
    getattr(client, method)(url, body, format="json")
    res = getattr(client, method)(url, body, format="json")
    assert res.status_code == 429 and res.data["error"]["code"] == "THROTTLED"


@pytest.mark.parametrize(
    "scope,view_path",
    [
        ("vote", "apps.queue_eng.views.VoteView"),
        ("skip", "apps.rooms.views.SkipVoteView"),
        ("state", "apps.rooms.views.StateView"),
        ("join", "apps.rooms.views.JoinView"),
        ("login", "apps.accounts.views.LoginView"),
        ("suggest", "apps.catalog.views.SuggestView"),
        ("search", "apps.catalog.views.SearchView"),
    ],
)
def test_every_throttle_scope_is_attached(scope, view_path):
    from django.utils.module_loading import import_string

    assert import_string(view_path).throttle_scope == scope


def _walk_keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk_keys(v)


def test_state_snapshot_never_exposes_email():
    room = RoomFactory()
    member = MembershipFactory(room=room)
    QueueItem.objects.create(room=room, track=TrackFactory(), added_by=member.user)
    advance(room.pk, None, "COMPLETED")
    data = snapshot.state(room.code, member.user, None, None)
    assert "email" not in set(_walk_keys(data))
    assert member.user.email not in json.dumps(data, default=str)


def test_recap_never_exposes_email(auth_client):
    room = RoomFactory()
    member = MembershipFactory(room=room)
    data = auth_client(member.user).get(f"/api/rooms/{room.code}/recap/").data
    assert "email" not in set(_walk_keys(dict(data)))


@pytest.mark.parametrize(
    "url,body",
    [
        ("/api/catalog/search/", {"q": "x" * 201}),
        ("/api/rooms/", {"name": "r", "skip_threshold_pct": 101}),
        ("/api/rooms/", {"name": "r", "max_tracks_per_user": 0}),
        ("/api/rooms/", {"name": "x" * 81}),
    ],
)
def test_input_bounds_are_enforced(auth_client, url, body):
    res = auth_client(UserFactory()).post(url, body, format="json")
    assert res.status_code == 400 and res.data["error"]["code"] == "VALIDATION_ERROR"


def test_bulk_enqueue_is_capped_at_50(auth_client):
    room = RoomFactory()
    res = auth_client(room.host).post(
        f"/api/rooms/{room.code}/queue/",
        {"search_cache_id": 1, "track_ids": list(range(1, 52))},
        format="json",
    )
    assert res.status_code == 400
