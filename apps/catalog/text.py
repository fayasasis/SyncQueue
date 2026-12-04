"""Catalog text keys: ``search_key`` (prefix suggest) and ``dedupe_key`` (cross-provider dedupe)."""

import re

from apps.catalog.search.parser import fold_token
from apps.core.text import collapse_ws, strip_punct

_FEAT = re.compile(
    r"\s*[\(\[]\s*(?:feat\.?|ft\.?|featuring|with)\s+[^\)\]]*[\)\]]"
    r"|\s+(?:feat\.?|ft\.?|featuring)\s+.*$",
    re.I,
)
_EDITION_WORDS = r"(?:remaster(?:ed)?|version|edit|mono|stereo|live|from)"
_EDITION = re.compile(
    rf"\s*[\(\[][^\)\]]*\b{_EDITION_WORDS}\b[^\)\]]*[\)\]]|\s+-\s+.*\b{_EDITION_WORDS}\b.*$",
    re.I,
)
_ARTIST_SPLIT = re.compile(r"\s*(,|&| and | x | feat\.? | ft\.? )\s*", re.I)


def fold(text: str) -> str:
    return collapse_ws(" ".join(fold_token(t) for t in (text or "").split())).lower()


def search_key(title: str, artist: str) -> str:
    return fold(f"{title} {artist}")[:255]


def primary_artist(artist: str) -> str:
    return _ARTIST_SPLIT.split(artist or "", maxsplit=1)[0]


def dedupe_key(title: str, artist: str) -> str:
    clean_title = _EDITION.sub("", _FEAT.sub("", title or ""))
    base = strip_punct(f"{clean_title} {primary_artist(artist)}")
    return fold(base)[:255]
