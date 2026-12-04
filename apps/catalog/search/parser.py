"""Raw query → ``ParsedQuery`` (FR-1.2, FR-1.4, §7.5 normalization steps 1–4)."""

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from apps.catalog.search import lexicon as lx
from apps.core.text import ascii_fold, collapse_ws, strip_punct

DEFAULT_LIMIT = 25
MIN_LIMIT, MAX_LIMIT = 5, 50
MAX_QUERY_LEN = 200

_QUOTED = re.compile(r"[\"“”']([^\"“”']{2,})[\"“”']")
_TIME = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?\s?m\.?|p\.?\s?m\.?)(?=\W|$)")
_COUNT = re.compile(r"\b(\d{1,3})\s*(?:songs?|tracks?|hits?)\b")
_YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
_DECADE = re.compile(r"\b(?:19|20)?(\d)0'?s\b")
_SPELL_CUTOFF = 0.82

_LANG = set(lx.LANGUAGES)
_MOOD = set(lx.MOODS)
_GENRE = set(lx.GENRES)
_VOCAB_SET = set(lx.VOCAB)


@dataclass(frozen=True)
class ParsedQuery:
    raw: str
    tokens: tuple[str, ...] = ()
    limit: int = DEFAULT_LIMIT
    year_from: int | None = None
    year_to: int | None = None
    languages: tuple[str, ...] = ()
    moods: tuple[str, ...] = ()
    genres: tuple[str, ...] = ()
    scenes: tuple[str, ...] = ()
    quoted: str | None = None
    by_artist: str | None = None
    fixes: tuple[tuple[str, str], ...] = ()
    display: str = field(default="", compare=False)

    @property
    def has_facets(self) -> bool:
        return bool(self.languages or self.moods or self.genres or self.year_from)

    def as_json(self) -> dict:
        return {
            "limit": self.limit,
            "year_from": self.year_from,
            "year_to": self.year_to,
            "languages": list(self.languages),
            "moods": list(self.moods),
            "genres": list(self.genres),
            "scenes": list(self.scenes),
            "tokens": list(self.tokens),
            "quoted": self.quoted,
            "by_artist": self.by_artist,
            "fixes": [list(f) for f in self.fixes],
        }


def fold_token(token: str) -> str:
    """ASCII-fold Latin text (``café`` → ``cafe``) but keep non-Latin scripts intact."""
    folded = ascii_fold(token)
    return folded if folded else token


def _clean(text: str) -> str:
    text = strip_punct(text, keep=":")
    return collapse_ws(" ".join(fold_token(t) for t in text.split()))


def _time_scene(hour: int, meridiem: str) -> str | None:
    pm = meridiem.startswith("p")
    if pm and hour != 12:
        hour += 12
    if not pm and hour == 12:
        hour = 0
    if 0 <= hour <= 4 or hour >= 21:
        return "late_night"
    if 5 <= hour <= 8:
        return "morning"
    return None


@lru_cache(maxsize=4096)
def spell_fix(token: str) -> str | None:
    if token in lx.MISSPELLINGS:
        return lx.MISSPELLINGS[token]
    if len(token) < 4 or token in _VOCAB_SET or token in lx.STOPWORDS or not token.isascii():
        return None
    match = difflib.get_close_matches(token, lx.SPELL_TARGETS, n=1, cutoff=_SPELL_CUTOFF)
    if not match:
        squeezed = re.sub(r"(.)\1+", r"\1", token)
        if squeezed != token:
            match = difflib.get_close_matches(squeezed, lx.SPELL_TARGETS, n=1, cutoff=_SPELL_CUTOFF)
    return match[0] if match else None


def _add(bucket: list[str], value: str) -> None:
    if value and value not in bucket:
        bucket.append(value)


def parse(raw: str) -> ParsedQuery:
    display = collapse_ws(unicodedata.normalize("NFKC", raw or ""))[:MAX_QUERY_LEN]
    text = display.lower()

    quoted = None
    if m := _QUOTED.search(text):
        quoted = _clean(m.group(1)) or None
        text = text[: m.start()] + " " + text[m.end() :]

    scenes: list[str] = []
    for m in list(_TIME.finditer(text)):
        _add(scenes, _time_scene(int(m.group(1)), m.group(3)) or "")
    text = _TIME.sub(" ", text)

    by_artist = None
    if " by " in f" {text} ":
        head, _, tail = f" {text} ".partition(" by ")
        tail_clean = _clean(tail)
        if tail_clean:
            by_artist = tail_clean
            text = head

    limit = DEFAULT_LIMIT
    if m := _COUNT.search(text):
        limit = max(MIN_LIMIT, min(MAX_LIMIT, int(m.group(1))))
        text = text[: m.start()] + " " + text[m.end() :]

    year_from = year_to = None
    if m := _YEAR.search(text):
        year_from = year_to = int(m.group(1))
        text = text[: m.start()] + " " + text[m.end() :]
    elif m := _DECADE.search(text):
        d = int(m.group(1))
        year_from = (1900 if d >= 5 else 2000) + d * 10
        year_to = year_from + 9
        text = text[: m.start()] + " " + text[m.end() :]

    text = _clean(text)
    for phrase in sorted({**lx.SCENE_PHRASES, **lx.SYNONYMS}, key=len, reverse=True):
        if " " in phrase and f" {phrase} " in f" {text} ":
            replacement = lx.SCENE_PHRASES.get(phrase) or lx.SYNONYMS[phrase]
            text = collapse_ws(f" {text} ".replace(f" {phrase} ", f" {replacement} "))

    languages: list[str] = []
    moods: list[str] = []
    genres: list[str] = []
    tokens: list[str] = []
    fixes: list[tuple[str, str]] = []
    for token in text.split():
        if token.isdigit():
            tokens.append(token)
            continue
        if token in lx.STOPWORDS:
            continue
        canonical = token
        if token not in _VOCAB_SET and token not in lx.SCENES:
            fixed = spell_fix(token)
            if fixed:
                fixes.append((token, fixed))
                canonical = fixed
        if canonical in lx.SCENES:
            tag = lx.SCENES[canonical][0]
            _add(scenes, tag)
            if tag in _MOOD:
                _add(moods, tag)
            continue
        if canonical in lx.TIME_CUES:
            _add(scenes, lx.TIME_CUES[canonical])
            continue
        canonical = lx.SYNONYMS.get(canonical, canonical)
        if canonical in _LANG:
            _add(languages, canonical)
        elif canonical in _MOOD and canonical not in _GENRE:
            _add(moods, canonical)
        elif canonical in _GENRE:
            _add(genres, canonical)
            if canonical in _MOOD:
                _add(moods, canonical)
        elif canonical in lx.STOPWORDS:
            continue
        else:
            tokens.append(canonical)

    return ParsedQuery(
        raw=raw or "",
        tokens=tuple(tokens),
        limit=limit,
        year_from=year_from,
        year_to=year_to,
        languages=tuple(languages),
        moods=tuple(moods),
        genres=tuple(genres),
        scenes=tuple(scenes),
        quoted=quoted,
        by_artist=by_artist,
        fixes=tuple(fixes),
        display=display,
    )
