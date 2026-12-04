"""Crowd-DJ badges (FR-6.3): deterministic, one per participant, everyone gets one."""

PRIMARY = [
    (
        "VIBE_ARCHITECT",
        "🏛",
        "The Vibe Architect",
        "net_upvotes_received",
        lambda s: s["net_upvotes_received"] > 0,
    ),
    ("GATEKEEPER", "🛡", "The Gatekeeper", "skip_alignment", lambda s: s["skip_votes_cast"] >= 2),
    (
        "EXPLORER",
        "🧭",
        "The Explorer",
        "distinct_genres_added",
        lambda s: s["distinct_genres_added"] >= 3,
    ),
    ("NIGHT_OWL", "🦉", "Night Owl", "night_adds", lambda s: s["night_adds"] >= 1),
]
FALLBACK = [
    ("HYPE_MACHINE", "🔥", "The Hype Machine", "upvotes_cast"),
    ("SPARK", "✨", "The Spark", "reactions_sent"),
    ("DJ_WHISPERER", "🎛", "The DJ Whisperer", "vibe_requests"),
    ("VOICE", "💬", "The Voice", "messages_sent"),
    ("CURATOR", "📦", "The Curator", "crates_shared"),
    ("LOYAL_LISTENER", "🎧", "The Loyal Listener", "present_ms"),
]
CROWD = ("CROWD", "🎵", "The Crowd")


def _reason(code: str, s: dict) -> str:
    minutes = round(s["present_ms"] / 60000)
    return {
        "VIBE_ARCHITECT": f"+{s['net_upvotes_received']} net upvotes on {s['tracks_added']} tracks",
        "GATEKEEPER": (
            f"{round(s['skip_alignment'] * 100)}% of {s['skip_votes_cast']} skip votes "
            "matched the room"
        ),
        "EXPLORER": f"Added {s['distinct_genres_added']} different genres",
        "NIGHT_OWL": f"Queued {s['night_adds']} tracks after midnight",
        "HYPE_MACHINE": f"Cast {s['upvotes_cast']} upvotes",
        "SPARK": f"Sent {s.get('reactions_sent', 0)} live reactions",
        "DJ_WHISPERER": f"Steered the Auto-DJ {s.get('vibe_requests', 0)} times from chat",
        "VOICE": f"Sent {s.get('messages_sent', 0)} chat messages",
        "CURATOR": f"Shared {s['crates_shared']} crates",
        "LOYAL_LISTENER": f"Stayed for {minutes} minutes",
        "CROWD": "Part of the crowd that kept the vibe going",
    }[code]


def assign(users: dict[int, dict]) -> list[dict]:
    """``users`` maps user_id → per-user stats (with ``joined_at`` for tie-breaks)."""
    order = sorted(users.values(), key=lambda s: (s["joined_at"], s["user_id"]))
    holder: dict[int, tuple[str, str, str]] = {}

    def winner(metric: str, eligible) -> dict | None:
        candidates = [s for s in order if s["user_id"] not in holder and eligible(s)]
        if not candidates:
            return None
        best = max(s.get(metric, 0) for s in candidates)
        return next(s for s in candidates if s.get(metric, 0) == best)  # earliest joined wins ties

    for code, emoji, title, metric, eligible in PRIMARY:
        if (w := winner(metric, eligible)) is not None:
            holder[w["user_id"]] = (code, emoji, title)
    for code, emoji, title, metric in FALLBACK:
        if (w := winner(metric, lambda s, m=metric: s.get(m, 0) > 0)) is not None:
            holder[w["user_id"]] = (code, emoji, title)

    result = []
    for s in order:
        code, emoji, title = holder.get(s["user_id"], CROWD)
        result.append(
            {
                "user_id": s["user_id"],
                "display_name": s["display_name"],
                "badge": code,
                "emoji": emoji,
                "title": title,
                "reason": _reason(code, s),
            }
        )
    return result
