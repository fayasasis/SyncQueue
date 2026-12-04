from django.db import models


class Track(models.Model):
    class Source(models.TextChoices):
        ITUNES = "ITUNES"
        AUDIUS = "AUDIUS"
        UPLOAD = "UPLOAD"  # reserved (ADR-14), not implemented in v1

    class FeatureSource(models.TextChoices):
        PROVIDER = "PROVIDER"
        HEURISTIC = "HEURISTIC"
        LLM = "LLM"

    source = models.CharField(max_length=8, choices=Source.choices)
    external_id = models.CharField(max_length=128)
    title = models.CharField(max_length=255)
    artist = models.CharField(max_length=255)
    album = models.CharField(max_length=255, blank=True)
    genre = models.CharField(max_length=64, blank=True)
    language = models.CharField(max_length=32, null=True, blank=True)  # noqa: DJ001 - NULL is meaningful (?6.4)
    release_year = models.SmallIntegerField(null=True, blank=True)
    explicit = models.BooleanField(default=False)
    artwork_url = models.CharField(max_length=500, blank=True)
    preview_url = models.CharField(max_length=500, null=True, blank=True)  # noqa: DJ001 - NULL is meaningful (?6.4)
    stream_url = models.CharField(max_length=500, null=True, blank=True)  # noqa: DJ001 - NULL is meaningful (?6.4)
    youtube_video_id = models.CharField(max_length=16, null=True, blank=True)  # noqa: DJ001 - NULL is meaningful (?6.4)
    youtube_checked_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.IntegerField(default=0)
    bpm = models.SmallIntegerField(null=True, blank=True)
    energy_score = models.FloatField(default=0.5)
    mood_tags = models.CharField(max_length=255, blank=True)
    feature_source = models.CharField(
        max_length=10, choices=FeatureSource.choices, default=FeatureSource.HEURISTIC
    )
    feature_vec = models.JSONField(default=list, blank=True)
    popularity = models.IntegerField(default=0)
    search_key = models.CharField(max_length=255, db_index=True)
    dedupe_key = models.CharField(max_length=255, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["source", "external_id"], name="uq_track_source_ext")
        ]
        indexes = [
            models.Index(fields=["artist"], name="idx_track_artist"),
            models.Index(fields=["language", "energy_score"], name="idx_track_lang_energy"),
        ]

    def __str__(self) -> str:
        return f"{self.title} — {self.artist}"

    @property
    def has_full_stream(self) -> bool:
        return bool(self.stream_url)


class SearchCache(models.Model):
    class IntentType(models.TextChoices):
        EXACT = "EXACT"
        ENTITY = "ENTITY"
        SCENE = "SCENE"

    class Layer(models.TextChoices):
        L2 = "L2"
        L3 = "L3"

    normalized_key = models.CharField(max_length=255, unique=True)
    sample_query = models.CharField(max_length=255)
    display_title = models.CharField(max_length=120)
    intent_type = models.CharField(max_length=8, choices=IntentType.choices)
    parsed_json = models.JSONField(default=dict, blank=True)
    layer_used = models.CharField(max_length=8, choices=Layer.choices)
    hit_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    tracks = models.ManyToManyField(Track, through="SearchCacheTrack", related_name="+")

    def __str__(self) -> str:
        return self.display_title


class SearchCacheTrack(models.Model):
    search_cache = models.ForeignKey(SearchCache, on_delete=models.CASCADE, related_name="items")
    track = models.ForeignKey(Track, on_delete=models.CASCADE, related_name="+")
    position = models.SmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["search_cache", "track"], name="uq_cache_track")
        ]
        indexes = [models.Index(fields=["search_cache", "position"], name="idx_cache_position")]

    def __str__(self) -> str:
        return f"{self.search_cache_id}#{self.position}"
