"""Chat-driven vibe requests: "@dj more punjabi party", "@dj slow it down" (post-v1 §17).

Requests reuse the search lexicon, so anything the search box understands (moods, genres,
languages, synonyms, spell-fixes) also steers the Auto-DJ. Only messages addressed to the DJ
are parsed, so ordinary chat ("I love this") never shifts the room's taste.
"""

import re
from datetime import timedelta

import numpy as np

from apps.ai_dj import vectors
from apps.catalog.search.parser import parse
from apps.core.timeutils import now, to_ms

ADDRESS = re.compile(r"(^|\s)[@/]dj\b[:,]?", re.IGNORECASE)
ENERGY_UP = re.compile(
    r"\b(more energy|faster|speed it up|turn it up|pump it|hype|banger|bangers|harder|louder|"
    r"upbeat|energetic)\b",
    re.IGNORECASE,
)
ENERGY_DOWN = re.compile(
    r"\b(slower|slow it down|calm(er)?|chill(er)? down|softer|mellow|relax(ing)?|tone it down|"
    r"quieter|wind down)\b",
    re.IGNORECASE,
)
WINDOW = timedelta(minutes=15)
MAX_REQUESTS = 5
WEIGHT = 0.6  # an explicit request should win the next pick
ENERGY_STEP = 0.25


def is_request(text: str) -> bool:
    return bool(ADDRESS.search(text or ""))


def parse_request(text: str) -> dict | None:
    """Returns the vibe for a message addressed to the DJ, ``{}`` if nothing was understood,
    or ``None`` when the message isn't a DJ request at all."""
    if not is_request(text):
        return None
    body = ADDRESS.sub(" ", text).strip()
    energy = 1 if ENERGY_UP.search(body) else -1 if ENERGY_DOWN.search(body) else 0
    parsed = parse(body) if body else None
    vibe = {
        "moods": list(parsed.moods) if parsed else [],
        "genres": list(parsed.genres) if parsed else [],
        "languages": list(parsed.languages) if parsed else [],
        "energy": energy,
    }
    if energy and vibe["moods"] == ["energetic" if energy > 0 else "chill"]:
        vibe["moods"] = []  # "hype"/"calm" already expressed as an energy nudge
    return vibe if any(vibe.values()) else {}


def remember(room, message_id: int, vibe: dict) -> None:
    """Record a request on the (locked) room row; caller saves ``dj_requests``."""
    entry = {"id": message_id, "at_ms": to_ms(now()), "vibe": vibe}
    room.dj_requests = [entry, *(room.dj_requests or [])][:MAX_REQUESTS]


def forget(room, message_id: int) -> bool:
    kept = [r for r in (room.dj_requests or []) if r.get("id") != message_id]
    changed = len(kept) != len(room.dj_requests or [])
    room.dj_requests = kept
    return changed


def recent_requests(room) -> list[dict]:
    cutoff = to_ms(now() - WINDOW)
    return [
        r["vibe"] for r in (room.dj_requests or []) if r.get("at_ms", 0) >= cutoff and r.get("vibe")
    ]


def active(room) -> dict:
    """Union of the facets asked for in the window, newest request first."""
    merged = {"languages": [], "moods": [], "genres": []}
    for req in recent_requests(room):
        for key in merged:
            merged[key] += [v for v in req.get(key, []) if v not in merged[key]]
    return merged


def request_vector(requests: list[dict]) -> tuple[np.ndarray | None, int]:
    """Blend recent requests (newest weighs most) into one vector plus a net energy nudge."""
    if not requests:
        return None, 0
    total = np.zeros(vectors.DIM, dtype=np.float32)
    energy = 0.0
    for k, req in enumerate(requests):
        w = 0.6**k
        energy += w * req.get("energy", 0)
        moods, genres, langs = req.get("moods", []), req.get("genres", []), req.get("languages", [])
        if not (moods or genres or langs):
            continue
        v = vectors.build(
            None, None, moods, genres[0] if genres else None, langs[0] if langs else None
        )
        v[0] = v[1] = 0.0  # tempo/energy come from the explicit nudge, not the neutral prior
        total += w * vectors.normalize(v)
    nudge = 1 if energy > 0.3 else -1 if energy < -0.3 else 0
    if not total.any():
        return None, nudge
    return vectors.normalize(total), nudge


def apply(target: np.ndarray, room) -> np.ndarray:
    vec, nudge = request_vector(recent_requests(room))
    if vec is None and not nudge:
        return target
    out = target.copy()
    if vec is not None:
        out = (1 - WEIGHT) * out + WEIGHT * vec
    if nudge:
        out[0] = max(0.0, out[0] + nudge * ENERGY_STEP * 0.5)
        out[1] = max(0.0, out[1] + nudge * ENERGY_STEP)
    return vectors.normalize(out.astype(np.float32))


def describe(vibe: dict | None) -> str:
    if not vibe:
        return ""
    parts = [*vibe.get("languages", []), *vibe.get("moods", []), *vibe.get("genres", [])]
    if vibe.get("energy"):
        parts.append("more energy" if vibe["energy"] > 0 else "calmer")
    return ", ".join(parts)
