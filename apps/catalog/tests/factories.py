import random

import factory

from apps.catalog import features
from apps.catalog.models import Track
from apps.catalog.search.lexicon import GENRES, LANGUAGES
from apps.catalog.text import dedupe_key, search_key

TITLE_WORDS = {
    "malayalam": ["Malare", "Pranayam", "Mazha", "Nilavu", "Kanmani", "Poove", "Thennal"],
    "tamil": ["Kadhal", "Mazhai", "Nenje", "Vaanam", "Kanne", "Kuthu", "Thalaivaa"],
    "hindi": ["Ishq", "Dil", "Barsaat", "Raat", "Sapna", "Pyaar", "Safar"],
    "english": ["Midnight", "Highway", "Golden", "Echoes", "Neon", "Summer", "Rain"],
    "korean": ["Butter", "Dynamite", "Spring", "Daydream", "Mirror", "Stay", "Light"],
}
ARTISTS = [
    "Vijay Yesudas",
    "Sid Sriram",
    "Arijit Singh",
    "Shreya Ghoshal",
    "Anirudh",
    "Tovino Beats",
    "Lofi Kerala",
    "Neon Drive",
    "Monsoon Trio",
    "BTS",
]
SUFFIXES = ["", " (Remix)", " (Unplugged)", " Slowed Reverb", " Love Theme", " Party Mix", ""]


def realistic_title(n: int, language: str) -> str:
    rng = random.Random(n)
    words = TITLE_WORDS.get(language, TITLE_WORDS["english"])
    return f"{rng.choice(words)} {rng.choice(words)}{rng.choice(SUFFIXES)} {n}"


class TrackFactory(factory.django.DjangoModelFactory):
    source = Track.Source.AUDIUS
    external_id = factory.Sequence(lambda n: f"ext{n}")
    language = factory.Sequence(lambda n: list(TITLE_WORDS)[n % len(TITLE_WORDS)])
    title = factory.LazyAttributeSequence(lambda o, n: realistic_title(n, o.language))
    artist = factory.Sequence(lambda n: ARTISTS[n % len(ARTISTS)])
    album = ""
    genre = factory.Sequence(lambda n: GENRES[n % len(GENRES)])
    release_year = factory.Sequence(lambda n: 1990 + n % 36)
    duration_ms = 200_000
    popularity = factory.Sequence(lambda n: (n * 37) % 1000)
    stream_url = factory.LazyAttribute(
        lambda o: f"https://api.audius.co/v1/tracks/{o.external_id}/stream?app_name=SyncQueue"
    )
    preview_url = factory.LazyAttribute(lambda o: o.stream_url)
    search_key = ""
    dedupe_key = ""

    class Meta:
        model = Track

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        track = model_class(*args, **kwargs)
        prepare(track)
        track.save()
        return track


def prepare(track: Track) -> Track:
    if track.language not in LANGUAGES:
        track.language = None
    features.apply(track)
    track.search_key = search_key(track.title, track.artist)
    track.dedupe_key = dedupe_key(track.title, track.artist)
    return track


def bulk_tracks(n: int, **overrides) -> list[Track]:
    built = [prepare(t) for t in TrackFactory.build_batch(n, **overrides)]
    Track.objects.bulk_create(built, batch_size=500)
    # MySQL does not return primary keys from bulk_create; re-select in build order.
    by_ext = {
        t.external_id: t
        for t in Track.objects.filter(external_id__in=[b.external_id for b in built])
    }
    return [by_ext[t.external_id] for t in built]
