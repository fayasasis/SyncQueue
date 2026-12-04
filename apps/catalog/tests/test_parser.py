import time

import pytest

from apps.ai_dj.vectors import DIM
from apps.catalog.search import lexicon as lx
from apps.catalog.search.normalize import canonical_key
from apps.catalog.search.parser import ParsedQuery, parse


def test_lexicon_dimensions_define_44_dim_vector():
    assert (len(lx.LANGUAGES), len(lx.MOODS), len(lx.GENRES)) == (14, 12, 16)
    assert DIM == 44
    assert set(lx.GENRE_PRIORS) == set(lx.GENRES)
    assert all(m in lx.MOODS for _, _, moods in lx.GENRE_PRIORS.values() for m in moods)
    assert set(lx.GENRE_ALIASES.values()) <= set(lx.GENRES)
    assert set(lx.MOOD_ALIASES.values()) <= set(lx.MOODS)


# (input, expected attributes) — attributes not listed are not asserted.
CASES = [
    ("late night coding vibe 50 songs", {"limit": 50, "scenes": {"late_night", "focus"}}),
    (
        "Malayalam 2026 romantic Tovino song list",
        {
            "languages": {"malayalam"},
            "year": (2026, 2026),
            "moods": {"romantic"},
            "tokens": ("tovino",),
        },
    ),
    ("loofy beats", {"fixes": (("loofy", "lofi"),), "genres": {"lofi"}}),
    ("songs for a 3:00 a.m. driving", {"scenes": {"late_night", "night_drive"}, "tokens": ()}),
    ('"Smooth Like Butter"', {"quoted": "smooth like butter", "tokens": ()}),
    ("hindi 90s", {"languages": {"hindi"}, "year": (1990, 1999)}),
    ("malyalam melody", {"fixes": (("malyalam", "malayalam"),), "moods": {"romantic"}}),
    ("tamil kuthu 2000s", {"languages": {"tamil"}, "moods": {"party"}, "year": (2000, 2009)}),
    ("80s retro", {"year": (1980, 1989), "moods": {"nostalgic"}}),
    ("top 10 songs", {"limit": 10, "tokens": ()}),
    ("give me 3 songs", {"limit": 5}),
    ("500 tracks of lofi", {"limit": 50, "genres": {"lofi"}}),
    ("hip hop workout", {"genres": {"hiphop"}, "moods": {"energetic"}}),
    ("lo-fi beats to study", {"genres": {"lofi"}, "scenes": {"focus"}, "tokens": ("beats",)}),
    ("Smooth Like Butter by BTS", {"by_artist": "bts", "tokens": ("smooth", "like", "butter")}),
    ("songs by arijit", {"by_artist": "arijit", "tokens": ()}),
    ("rainy day melodies", {"scenes": {"rainy"}, "moods": {"romantic"}, "tokens": ("day",)}),
    ("monsoon malayalam", {"scenes": {"rainy"}, "languages": {"malayalam"}}),
    ("sunrise chill", {"scenes": {"morning"}, "moods": {"chill"}}),
    ("midnight ghazal", {"scenes": {"late_night"}, "genres": {"ghazal"}}),
    ("6 am run", {"scenes": {"morning"}, "tokens": ("run",)}),
    ("11pm drive", {"scenes": {"late_night", "night_drive"}}),
    ("2 pm study", {"scenes": {"focus"}}),
    ("kpop dance", {"languages": {"korean"}, "moods": {"party"}}),
    ("bollywood 2010s", {"genres": {"film"}, "year": (2010, 2019)}),
    ("mollywood hits", {"languages": {"malayalam"}, "tokens": ()}),
    ("sad tamil songs", {"moods": {"sad"}, "languages": {"tamil"}}),
    ("devotional bhakti", {"genres": {"devotional"}, "moods": {"devotional"}}),
    ("Café del Mar", {"tokens": ("cafe", "del", "mar")}),
    ("   EXTRA   spaces   ", {"tokens": ("extra", "spaces")}),
    ("", {"tokens": (), "limit": 25}),
    ("gym motivation", {"scenes": {"workout"}, "tokens": ("motivation",)}),
    (
        "party songs malayalam",
        {"scenes": {"party"}, "moods": {"party"}, "languages": {"malayalam"}},
    ),
    ("greenery", {"scenes": {"nature"}}),
    ("sitting in my house in front of a greenery view", {"scenes": {"nature"}, "genres": set()}),
    ("chil vibes", {"moods": {"chill"}, "fixes": (("chil", "chill"),)}),
    ("romantik telgu", {"moods": {"romantic"}, "languages": {"telugu"}}),
    ("2026", {"year": (2026, 2026), "tokens": ()}),
    ("1999 hindi film", {"year": (1999, 1999), "genres": {"film"}}),
    ("ambient focus", {"genres": {"ambient"}, "scenes": {"focus"}, "moods": {"focus"}}),
    ("road trip anthems", {"scenes": {"night_drive"}, "tokens": ("anthems",)}),
    ("tovino", {"tokens": ("tovino",)}),
    ("ഹൃദയം songs", {"tokens": ("ഹൃദയം",)}),
]


@pytest.mark.parametrize("raw,expected", CASES, ids=[c[0] or "<empty>" for c in CASES])
def test_parser_table(raw, expected):
    p = parse(raw)
    actual = {
        "limit": p.limit,
        "scenes": set(p.scenes),
        "languages": set(p.languages),
        "moods": set(p.moods),
        "genres": set(p.genres),
        "tokens": p.tokens,
        "fixes": p.fixes,
        "quoted": p.quoted,
        "by_artist": p.by_artist,
        "year": (p.year_from, p.year_to),
    }
    for key, value in expected.items():
        assert actual[key] == value, f"{key}: {actual[key]!r} != {value!r}"


def test_canonical_key_is_order_independent():
    a = canonical_key(parse("romantic malayalam 2026 tovino songs"))
    b = canonical_key(parse("tovino romantic songs 2026 malayalam"))
    assert a == b == "lang:malayalam|mood:romantic|year:2026-2026|n:25|tok:tovino"


def test_canonical_key_distinguishes_limits_and_hashes_long_keys():
    assert canonical_key(parse("lofi 10 songs")) != canonical_key(parse("lofi 20 songs"))
    long = ParsedQuery(raw="x", tokens=tuple(f"token{i:03d}" for i in range(40)))
    long_key = canonical_key(long)
    assert len(long_key) == 217 and "#" in long_key
    assert long_key == canonical_key(ParsedQuery(raw="y", tokens=tuple(reversed(long.tokens))))


def test_parse_is_fast():
    queries = [c[0] for c in CASES] * 25
    started = time.perf_counter()
    for q in queries[:1000]:
        parse(q)
    assert time.perf_counter() - started < 2.0
