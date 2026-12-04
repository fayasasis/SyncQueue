import pytest

from apps.catalog.search import local
from apps.catalog.search.parser import parse
from apps.catalog.tests.factories import TrackFactory

pytestmark = pytest.mark.django_db(transaction=True)


def test_ft_terms_strips_boolean_operators():
    assert local.ft_terms('+evil -"x" (drop*) a') == "evil drop"
    assert local.ft_terms("ab cd", prefix=True, required=True) == "+ab* +cd*"


def test_query_catalog_text_relevance_then_popularity():
    TrackFactory(title="Neon Golden", artist="Neon Echo", popularity=10, language="english")
    best = TrackFactory(
        title="Neon Golden Echoes", artist="Neon Echo", popularity=5, language="english"
    )
    TrackFactory(title="Unrelated", artist="Someone", popularity=999, language="english")

    ids = [t.pk for t in local.query_catalog(parse("neon golden echoes"))]
    assert ids[0] == best.pk and len(ids) == 2


def test_query_catalog_facet_only_falls_back_to_filters():
    hit = TrackFactory(title="Old Gold", language="hindi", release_year=1994, popularity=50)
    TrackFactory(title="New Gold", language="hindi", release_year=2021)
    TrackFactory(title="Other", language="tamil", release_year=1995)

    assert [t.pk for t in local.query_catalog(parse("hindi 90s"))] == [hit.pk]


def test_scene_expansion_titles_and_queries():
    title, queries = local.scene_expansion(parse("3am malayalam drive"))
    assert title == "Malayalam Late Night Drive"
    assert "malayalam travel songs" in queries and len(queries) <= 5

    _, no_lang = local.scene_expansion(parse("rain"))
    assert all("{lang}" not in q and not q.startswith(" ") for q in no_lang)


def test_display_titles():
    assert local.display_title(parse("hindi 90s")) == "Hindi 90s"
    assert local.display_title(parse('"smooth like butter"')) == "Smooth Like Butter"
    assert (
        local.display_title(parse("Malayalam 2026 romantic Tovino"))
        == "Malayalam Romantic 2026 · Tovino"
    )
