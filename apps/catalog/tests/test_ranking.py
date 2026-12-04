import pytest

from apps.catalog.search import ranking
from apps.catalog.search.parser import parse
from apps.catalog.tests.factories import TrackFactory

pytestmark = pytest.mark.django_db


def test_artist_cap_and_limit():
    tracks = [TrackFactory(title=f"Song {i}", artist="Same Artist") for i in range(6)]
    tracks += [TrackFactory(title=f"Other {i}", artist=f"Artist {i}") for i in range(3)]
    result = ranking.rank(tracks, parse("songs 5 songs"), ranking.Targets(), "ENTITY")
    assert len(result) == 5
    assert sum(t.artist == "Same Artist" for t in result) <= 3


def test_by_artist_queries_are_not_capped():
    tracks = [TrackFactory(title=f"Song {i}", artist="Arijit Singh") for i in range(6)]
    result = ranking.rank(tracks, parse("songs by arijit"), ranking.Targets(), "EXACT")
    assert len(result) == 6


def test_round_robin_interleaves_origins():
    a = [TrackFactory(title=f"Alpha {i}", artist=f"A{i}") for i in range(3)]
    b = [TrackFactory(title=f"Beta {i}", artist=f"B{i}") for i in range(3)]
    origin = {t.pk: "alpha" for t in a} | {t.pk: "beta" for t in b}
    targets = ranking.Targets(queries=("alpha", "beta"), origin=origin)
    result = ranking.rank([*a, *b], parse("mix"), targets, "SCENE")
    origins = [origin[t.pk] for t in result]
    assert origins[:4] in (["alpha", "beta"] * 2, ["beta", "alpha"] * 2)


def test_exact_pins_best_text_match_first():
    popular = TrackFactory(title="Butterflies Forever", artist="X", popularity=10_000)
    exact = TrackFactory(title="Smooth Like Butter", artist="BTS", popularity=1)
    result = ranking.rank(
        [popular, exact], parse('"smooth like butter"'), ranking.Targets(), "EXACT"
    )
    assert result[0].pk == exact.pk


def test_mood_and_bpm_fit_raise_score():
    fit = TrackFactory(title="Night", artist="A", genre="lofi")
    off = TrackFactory(title="Night", artist="B", genre="metal")
    targets = ranking.Targets(moods=("chill",), bpm=(70, 90))
    result = ranking.rank([off, fit], parse("night"), targets, "SCENE")
    assert result[0].pk == fit.pk
