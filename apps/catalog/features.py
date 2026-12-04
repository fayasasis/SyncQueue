"""Track feature estimator (§7.8, ADR-10): provider values first, then genre priors, keyword
adjustments and query context. Every track ends up with bpm / energy / moods / a 44-dim vector."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from apps.ai_dj import vectors
from apps.catalog.search.lexicon import (
    GENRE_PRIORS,
    LANGUAGES,
    MOODS,
    NEUTRAL_PRIOR,
    genre_family,
    mood_term,
)

MAX_MOODS = 4
BPM_RANGE = (50, 200)

_RULES: list[tuple[re.Pattern, float, float, tuple[str, ...]]] = [
    # pattern, energy delta, bpm multiplier, moods to add
    (re.compile(r"\b(remix|club|mashup|edm mix)\b"), 0.15, 1.08, ()),
    (re.compile(r"\b(unplugged|acoustic|lullaby)\b"), -0.20, 1.0, ()),
    (re.compile(r"\b(slowed|reverb|lofi)\b"), -0.05, 0.85, ("dreamy",)),
    (re.compile(r"\b(love|pranayam|ishq|kadhal|prema|pyaar|romance)\b"), 0.0, 1.0, ("romantic",)),
    (re.compile(r"\b(sad|broken|pain|tears|alone)\b"), -0.05, 1.0, ("sad",)),
    (re.compile(r"\b(party|dance|kuthu|dj)\b"), 0.10, 1.0, ("party",)),
]
_LATE_NIGHT = re.compile(r"\b(slowed|reverb)\b")


@dataclass
class Features:
    bpm: int
    energy: float
    moods: list[str] = field(default_factory=list)
    genre: str = ""
    language: str | None = None
    source: str = "HEURISTIC"
    late_night: bool = False

    @property
    def vector(self) -> list[float]:
        return vectors.to_list(
            vectors.build(self.bpm, self.energy, self.moods, self.genre, self.language)
        )


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def estimate(
    title: str,
    album: str = "",
    genre: str | None = None,
    provider_moods: Iterable[str] = (),
    provider_bpm: int | None = None,
    language: str | None = None,
    context=None,
) -> Features:
    """``context`` is the ``ParsedQuery`` that hydrated the track (or ``None``)."""
    family = genre_family(genre)
    used_provider = bool(family or provider_bpm)
    moods: list[str] = []
    for raw in provider_moods:
        m = mood_term(raw)
        if m and m not in moods:
            moods.append(m)
            used_provider = True

    prior_bpm, prior_energy, prior_moods = GENRE_PRIORS.get(family, NEUTRAL_PRIOR)
    bpm = float(provider_bpm or prior_bpm)
    energy = float(prior_energy)
    if not moods:
        moods = list(prior_moods)

    text = f"{title} {album}".lower()
    for pattern, d_energy, bpm_mult, add_moods in _RULES:
        if pattern.search(text):
            energy += d_energy
            if not provider_bpm:
                bpm *= bpm_mult
            for m in add_moods:
                if m not in moods:
                    moods.insert(0, m)

    if language not in LANGUAGES:
        language = None
    if context is not None:
        if language is None and len(context.languages) == 1:
            language = context.languages[0]
        for m in context.moods:
            if len(moods) >= 3:
                break
            if m in MOODS and m not in moods:
                moods.append(m)

    return Features(
        bpm=int(round(_clamp(bpm, *BPM_RANGE))),
        energy=round(_clamp(energy, 0.0, 1.0), 3),
        moods=moods[:MAX_MOODS],
        genre=family,
        language=language,
        source="PROVIDER" if used_provider else "HEURISTIC",
        late_night=bool(_LATE_NIGHT.search(text)),
    )


def apply(track, context=None, *, provider_moods: Iterable[str] = (), provider_bpm=None) -> None:
    """Compute and write features + vector onto an (unsaved or saved) ``Track`` instance."""
    if not provider_moods and track.mood_tags and track.feature_source == "PROVIDER":
        provider_moods = track.mood_tags.split(",")
    f = estimate(
        track.title,
        track.album,
        track.genre,
        provider_moods,
        provider_bpm or (track.bpm if track.feature_source == "PROVIDER" else None),
        track.language,
        context,
    )
    track.bpm = f.bpm
    track.energy_score = f.energy
    track.mood_tags = ",".join(f.moods)
    track.genre = f.genre or (track.genre or "")[:64]
    track.language = f.language
    track.feature_source = f.source
    track.feature_vec = f.vector
