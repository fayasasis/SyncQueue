import pytest

from apps.catalog.search.intent import ENTITY, EXACT, SCENE, classify
from apps.catalog.search.parser import parse

CATALOG = [("Smooth Like Butter", "BTS"), ("Malare", "Vijay Yesudas"), ("Kadhal Rojave", "SPB")]
ARTISTS = {"tovino", "arijit", "sid", "vijay", "anirudh", "bts"}


def hits(text):
    return [row for row in CATALOG if any(w in row[0].lower() for w in text.split())]


def known(token):
    return any(a.startswith(token) for a in ARTISTS)


CASES = [
    ('"Smooth Like Butter"', EXACT),
    ("smooth like butter", EXACT),
    ("Smooth Like Butter by BTS", EXACT),
    ("malare", EXACT),
    ("kadhal rojave", EXACT),
    ("songs by arijit", EXACT),
    ("Malayalam 2026 romantic Tovino", ENTITY),
    ("hindi 90s", ENTITY),
    ("tamil kuthu", ENTITY),
    ("lofi", ENTITY),
    ("arijit", ENTITY),
    ("anirudh hits", ENTITY),
    ("bollywood 2010s", ENTITY),
    ("korean pop", ENTITY),
    ("party songs malayalam", ENTITY),
    ("devotional", ENTITY),
    ("1999 hindi film", ENTITY),
    ("romantic", ENTITY),
    ("sid sriram melodies", ENTITY),
    ("tovino", ENTITY),
    ("sitting in my house in front of a greenery view", SCENE),
    ("late night coding vibe", SCENE),
    ("songs for a 3:00 a.m. driving", SCENE),
    ("rainy day with coffee and books", SCENE),
    ("monsoon malayalam", SCENE),
    ("highway at midnight", SCENE),
    ("music for my morning run in the park", SCENE),
    ("walking alone in an empty city", SCENE),
    ("gym motivation", SCENE),
    ("beach sunset with friends", SCENE),
    ("feeling nostalgic about college days", SCENE),
    ("random words here", SCENE),
]


@pytest.mark.parametrize("raw,expected", CASES)
def test_intent_table(raw, expected):
    assert classify(parse(raw), best_hits=hits, artist_exists=known) == expected


@pytest.mark.django_db(transaction=True)
def test_exact_with_seeded_track_uses_fulltext():
    from apps.catalog.tests.factories import TrackFactory

    TrackFactory(title="Smooth Like Butter", artist="BTS", language="korean")
    assert classify(parse("smooth like butter")) == EXACT
    assert classify(parse("Malayalam 2026 romantic Tovino")) == ENTITY
