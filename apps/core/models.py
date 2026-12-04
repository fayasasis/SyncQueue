from django.db import models


class ApiRateBucket(models.Model):
    key = models.CharField(max_length=64, unique=True)
    tokens = models.FloatField()
    capacity = models.FloatField()
    refill_per_s = models.FloatField()
    updated_at = models.DateTimeField()
    day = models.DateField(null=True, blank=True)
    day_count = models.IntegerField(default=0)
    day_limit = models.IntegerField(null=True, blank=True)

    def __str__(self) -> str:
        return self.key
