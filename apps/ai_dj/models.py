from django.db import models


class SessionRecap(models.Model):
    room = models.OneToOneField("rooms.Room", on_delete=models.CASCADE, related_name="recap")
    summary_text = models.TextField(blank=True)
    stats_json = models.JSONField(default=dict, blank=True)
    badges_json = models.JSONField(default=list, blank=True)
    generated_at = models.DateTimeField()
    is_final = models.BooleanField(default=False)
    source_version = models.PositiveBigIntegerField(default=0)

    def __str__(self) -> str:
        return f"Recap {self.room_id}"
