from datetime import UTC, datetime, timedelta

import pytest

from apps.ai_dj import badges, narrative
from apps.ai_dj.recap import arc_shape, compute_stats
from apps.catalog.tests.factories import TrackFactory
from apps.queue_eng.models import QueueItem, QueueVote, SkipVote
from apps.rooms.tests.factories import MembershipFactory, RoomFactory


@pytest.mark.parametrize(
    "series,shape",
    [
        ([0.2, 0.3, 0.45, 0.6, 0.75], "SLOW_BURN"),
        ([0.9, 0.75, 0.6, 0.45, 0.3], "COOL_DOWN"),
        ([0.4, 0.45, 0.9, 0.9, 0.85, 0.5, 0.4, 0.45, 0.4], "PEAK_AND_LAND"),
        ([0.1, 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.9], "ROLLERCOASTER"),
        ([0.5, 0.52, 0.49, 0.51, 0.5], "STEADY_CRUISE"),
        ([0.5], "STEADY_CRUISE"),
    ],
)
def test_arc_shapes(series, shape):
    assert arc_shape(series) == shape


def played(
    room,
    user,
    *,
    energy=0.5,
    genre="lofi",
    start,
    vote_score=0,
    end_reason="COMPLETED",
    created=None,
):
    item = QueueItem.objects.create(
        room=room,
        track=TrackFactory(genre=genre),
        added_by=user,
        status="SKIPPED" if end_reason == "VOTE_SKIP" else "PLAYED",
        end_reason=end_reason,
        vote_score=vote_score,
        started_at=start,
        ended_at=start + timedelta(minutes=3),
        playback_duration_ms=180_000,
    )
    item.track.energy_score = energy
    item.track.save(update_fields=["energy_score"])
    if created:
        QueueItem.objects.filter(pk=item.pk).update(created_at=created)
    return item


@pytest.mark.django_db
def test_stats_totals_and_night_owl_timezone():
    room = RoomFactory(timezone="Asia/Kolkata")
    a = MembershipFactory(room=room).user
    t0 = datetime(2026, 12, 4, 18, 0, tzinfo=UTC)
    # 23:30 UTC = 05:00 IST → not night; 20:00 UTC = 01:30 IST → night
    played(room, a, start=t0, vote_score=3, created=datetime(2026, 12, 4, 23, 30, tzinfo=UTC))
    played(
        room, a, start=t0 + timedelta(minutes=3), created=datetime(2026, 12, 4, 20, 0, tzinfo=UTC)
    )
    skipped = played(room, None, start=t0 + timedelta(minutes=6), end_reason="VOTE_SKIP")
    SkipVote.objects.create(queue_item=skipped, user=a)

    stats = compute_stats(room)
    assert (stats["tracks_played"], stats["tracks_skipped"], stats["unique_contributors"]) == (
        2,
        1,
        1,
    )
    assert stats["total_listening_ms"] == 3 * 180_000
    assert stats["skip_survival_rate"] == round(2 / 3, 3)
    user = stats["users"][a.pk]
    assert user["night_adds"] == 1
    assert (user["net_upvotes_received"], user["skip_votes_cast"], user["skip_alignment"]) == (
        3,
        1,
        1.0,
    )


def stat(uid, joined, **overrides):
    base = {
        "user_id": uid,
        "display_name": f"U{uid}",
        "joined_at": joined,
        "tracks_added": 0,
        "net_upvotes_received": 0,
        "upvote_efficiency": 0,
        "skip_votes_cast": 0,
        "skip_alignment": 0,
        "distinct_genres_added": 0,
        "night_adds": 0,
        "upvotes_cast": 0,
        "crates_shared": 0,
        "present_ms": 0,
    }
    return {**base, **overrides}


def test_badges_one_per_user_everyone_covered_and_ties_by_join_time():
    users = {
        1: stat(1, "2026-01-01T00:00:01", net_upvotes_received=5, tracks_added=3, night_adds=2),
        2: stat(2, "2026-01-01T00:00:02", net_upvotes_received=5, tracks_added=2, night_adds=2),
        3: stat(3, "2026-01-01T00:00:03", skip_votes_cast=2, skip_alignment=1.0),
        4: stat(4, "2026-01-01T00:00:04", upvotes_cast=7),
        5: stat(5, "2026-01-01T00:00:05", present_ms=60_000),
        6: stat(6, "2026-01-01T00:00:06"),
    }
    result = {b["user_id"]: b["badge"] for b in badges.assign(users)}
    assert result == {
        1: "VIBE_ARCHITECT",
        2: "NIGHT_OWL",
        3: "GATEKEEPER",
        4: "HYPE_MACHINE",
        5: "LOYAL_LISTENER",
        6: "CROWD",
    }
    assert len(set(result.values()) - {"CROWD"}) == 5
    assert badges.assign({}) == []


@pytest.mark.django_db
def test_narrative_template_and_polish_fallback(settings_syncq):
    room = RoomFactory()
    a = MembershipFactory(room=room).user
    t0 = datetime(2026, 12, 4, 18, 0, tzinfo=UTC)
    for k, e in enumerate([0.2, 0.35, 0.5, 0.7, 0.85]):
        played(room, a, energy=e, start=t0 + timedelta(minutes=3 * k))
    stats = compute_stats(room)
    text = narrative.template_text(stats, {a.pk: a.display_name})
    assert stats["arc_shape"] == "SLOW_BURN" and a.display_name in text
    assert narrative.polish(text, stats) == (text, False)  # LLM disabled → template
    assert narrative.template_text({"energy_arc": []}, {}) == narrative.EMPTY


@pytest.mark.django_db
def test_votes_cast_counts_only_upvotes():
    room = RoomFactory()
    a, b = MembershipFactory(room=room).user, MembershipFactory(room=room).user
    item = played(room, a, start=datetime(2026, 12, 4, tzinfo=UTC))
    QueueVote.objects.create(queue_item=item, user=b, vote_value=1)
    assert compute_stats(room)["users"][b.pk]["upvotes_cast"] == 1
