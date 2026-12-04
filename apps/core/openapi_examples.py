"""OpenAPI examples for the key endpoints (§8.7, §7.5)."""

from drf_spectacular.utils import OpenApiExample

TRACK = {
    "id": 55,
    "title": "Late Night Chill",
    "artist": "Suppa",
    "album": "",
    "artwork_url": "",
    "preview_url": "https://api.audius.co/v1/tracks/Xy12/stream?app_name=SyncQueue",
    "duration_ms": 214000,
    "bpm": 92,
    "energy": 0.41,
    "mood_tags": ["chill", "dreamy"],
    "genre": "lofi",
    "language": "english",
    "source": "AUDIUS",
    "has_full_stream": True,
}
SKIP = {
    "queue_item_id": 812,
    "votes": 3,
    "needed": 4,
    "pct": 60,
    "active_listeners": 6,
    "i_voted": True,
}

STATE_EXAMPLES = [
    OpenApiExample(
        "Changed (full snapshot)",
        value={
            "changed": True,
            "version": 1842,
            "server_now_ms": 1795417200123,
            "last_event_id": 9311,
            "skip": SKIP,
            "active_listeners": 6,
            "events": [
                {
                    "id": 9311,
                    "type": "QUEUED",
                    "actor": "Meera",
                    "actor_id": 4,
                    "payload": {"title": "Late Night Chill"},
                    "at_ms": 1795417190000,
                }
            ],
            "room": {
                "code": "NWC842",
                "display_code": "NWC-842",
                "name": "Hostel 4B",
                "state": "PLAYING",
                "host_id": 3,
                "settings": {
                    "skip_threshold_pct": 60,
                    "max_tracks_per_user": 5,
                    "auto_dj_enabled": True,
                    "autoplay_on_first_add": True,
                    "is_public": True,
                    "timezone": "Asia/Kolkata",
                },
            },
            "me": {
                "user_id": 7,
                "role": "LISTENER",
                "my_active_count": 2,
                "cap": 5,
                "can": {"playback": False, "moderate": False},
            },
            "playback": {
                "state": "PLAYING",
                "queue_item_id": 812,
                "source": "AUDIUS_STREAM",
                "url": TRACK["preview_url"],
                "youtube_video_id": None,
                "started_at_ms": 1795417123456,
                "paused_offset_ms": 0,
                "duration_ms": 214000,
                "track": TRACK,
                "added_by": {"id": 3, "display_name": "Anu", "avatar_color": "#7C5CFF"},
                "is_ai_pick": False,
            },
            "queue": [
                {
                    "id": 813,
                    "rank": 1,
                    "track": TRACK,
                    "added_by": {"id": 4, "display_name": "Meera", "avatar_color": "#00C2A8"},
                    "vote_score": 4,
                    "my_vote": 1,
                    "is_pinned": False,
                    "is_ai_pick": False,
                    "is_mine": False,
                    "created_at_ms": 1795417100000,
                }
            ],
            "members": [
                {
                    "user_id": 3,
                    "display_name": "Anu",
                    "avatar_color": "#7C5CFF",
                    "role": "HOST",
                    "active": True,
                }
            ],
            "crates": [
                {
                    "id": 77,
                    "title": "3 AM Highway Drive",
                    "shared_by": "Rahul",
                    "track_count": 25,
                    "search_cache_id": 391,
                    "last_shared_at_ms": 1795417000000,
                }
            ],
            "features": {"youtube": False},
        },
        response_only=True,
    ),
    OpenApiExample(
        "Unchanged (cheap poll)",
        value={
            "changed": False,
            "version": 1842,
            "server_now_ms": 1795417202130,
            "skip": SKIP,
            "active_listeners": 6,
            "events": [],
            "last_event_id": 9311,
        },
        response_only=True,
    ),
]

SEARCH_EXAMPLES = [
    OpenApiExample(
        "Scene query",
        value={"q": "songs for a 3:00 a.m. driving", "room_code": "NWC-842"},
        request_only=True,
    ),
    OpenApiExample(
        "Cold scene search (LLM layer)",
        value={
            "search_cache_id": 391,
            "display_title": "3 AM Highway Drive",
            "intent": "SCENE",
            "layer": "L3",
            "cached": False,
            "limit": 25,
            "facets": {"scenes": ["late_night", "night_drive"], "limit": 25},
            "fixes": [],
            "tracks": [TRACK],
            "crate_id": 77,
            "timing_ms": {"parse": 1.2, "llm": 820.0, "db": 35.0, "hydrate": 2140.0},
            "warnings": [],
        },
        response_only=True,
    ),
    OpenApiExample(
        "Cached repeat",
        value={
            "search_cache_id": 391,
            "display_title": "3 AM Highway Drive",
            "intent": "SCENE",
            "layer": "L3",
            "cached": True,
            "limit": 25,
            "facets": {"scenes": ["late_night", "night_drive"], "limit": 25},
            "fixes": [],
            "tracks": [TRACK],
            "crate_id": 77,
            "timing_ms": {"parse": 0.9, "cache": 4.1},
            "warnings": [],
        },
        response_only=True,
    ),
]

ENQUEUE_EXAMPLES = [
    OpenApiExample("Single track", value={"track_id": 55}, request_only=True),
    OpenApiExample("Queue All from a playlist", value={"search_cache_id": 391}, request_only=True),
    OpenApiExample(
        "Bulk, partially capped",
        value={
            "accepted": [{"queue_item_id": 900, "track": TRACK}],
            "rejected": [
                {"track_id": 56, "reason": "CAP_REACHED"},
                {"track_id": 57, "reason": "DUPLICATE"},
            ],
        },
        response_only=True,
    ),
]

SKIP_EXAMPLES = [
    OpenApiExample("Vote", value={"queue_item_id": 812}, request_only=True),
    OpenApiExample(
        "Quorum reached", value={**SKIP, "votes": 4, "advanced": True}, response_only=True
    ),
]

RECAP_EXAMPLES = [
    OpenApiExample(
        "Final recap",
        value={
            "summary": (
                "You opened at a mellow 84 BPM, peaked at 128 BPM during Night Drive added by "
                "Anu, and landed softly at the end."
            ),
            "stats": {
                "tracks_played": 24,
                "skip_survival_rate": 0.86,
                "arc_shape": "PEAK_AND_LAND",
            },
            "badges": [
                {
                    "user_id": 3,
                    "display_name": "Anu",
                    "badge": "VIBE_ARCHITECT",
                    "emoji": "🏛",
                    "title": "The Vibe Architect",
                    "reason": "+14 net upvotes on 6 tracks",
                }
            ],
            "generated_at_ms": 1795420000000,
            "is_final": True,
            "stale": False,
            "room": {"code": "NWC842", "display_code": "NWC-842", "name": "Hostel 4B"},
            "my_badge": None,
        },
        response_only=True,
    ),
]
