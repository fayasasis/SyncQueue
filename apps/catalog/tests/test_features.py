import numpy as np
import pytest

from apps.ai_dj import vectors
from apps.catalog.features import estimate
from apps.catalog.models import Track


def test_lofi_defaults_from_prior():
    f = estimate("Night Study", genre="Lo-Fi")
    assert (f.bpm, f.energy, f.genre) == (80, 0.3, "lofi")
    assert f.moods[:3] == ["chill", "focus", "dreamy"]
    assert f.source == "PROVIDER"


def test_remix_bumps_energy_and_bpm():
    base = estimate("Kanmani", genre="pop")
    remix = estimate("Kanmani (Club Remix)", genre="pop")
    assert remix.energy == pytest.approx(base.energy + 0.15)
    assert remix.bpm == round(base.bpm * 1.08)


def test_slowed_reverb_lowers_bpm_and_adds_dreamy():
    f = estimate("Pranayam slowed reverb", genre="film")
    assert f.bpm == round(100 * 0.85)
    assert "dreamy" in f.moods and "romantic" in f.moods and f.late_night


def test_unknown_genre_is_neutral_and_heuristic():
    f = estimate("Untitled", genre="Spoken Word")
    assert (f.bpm, f.energy, f.genre, f.source) == (100, 0.5, "", "HEURISTIC")


def test_provider_values_win_and_moods_are_mapped():
    f = estimate(
        "Track", genre="Electronic", provider_moods=["Peaceful", "Upbeat"], provider_bpm=140
    )
    assert f.bpm == 140 and f.moods == ["chill", "happy"] and f.genre == "edm"


def test_context_fills_language_and_low_priority_moods():
    from apps.catalog.search.parser import parse

    f = estimate("Mazha", genre="", context=parse("malayalam sad songs"))
    assert f.language == "malayalam" and "sad" in f.moods


def test_values_are_clamped():
    f = estimate("x", provider_bpm=400)
    assert f.bpm == 200


@pytest.mark.parametrize("genre", ["lofi", "Electronic", "", "Unknown"])
def test_vector_is_44_dim_unit_norm(genre):
    f = estimate("Some Song", genre=genre, language="tamil")
    v = np.asarray(f.vector)
    assert v.shape == (44,)
    assert np.linalg.norm(v) == pytest.approx(1.0, abs=1e-5)


def test_vector_blocks_land_in_expected_slots():
    v = vectors.build(120, 0.5, ["chill"], "lofi", "malayalam")
    raw = np.zeros(44)
    raw[0], raw[1] = 0.5, 0.75
    raw[vectors.MOOD_OFFSET] = 1.0
    raw[vectors.GENRE_OFFSET] = 0.8
    raw[vectors.LANG_OFFSET] = 1.2
    assert np.allclose(v, raw / np.linalg.norm(raw), atol=1e-6)


@pytest.mark.django_db
def test_every_factory_track_has_unit_vector():
    from apps.catalog.tests.factories import bulk_tracks

    bulk_tracks(50)
    for vec in Track.objects.values_list("feature_vec", flat=True):
        assert len(vec) == 44 and np.linalg.norm(vec) == pytest.approx(1.0, abs=1e-4)
