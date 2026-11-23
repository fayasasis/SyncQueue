import secrets

from django.contrib.auth.models import AbstractUser
from django.db import models

PALETTE = [
    "#7C5CFF",
    "#00C2A8",
    "#FF6B6B",
    "#FFB020",
    "#3DA5FF",
    "#E056FD",
    "#2ED573",
    "#FF8C42",
]


def random_color() -> str:
    return secrets.choice(PALETTE)


class User(AbstractUser):
    email = models.EmailField(unique=True)
    display_name = models.CharField(max_length=40, blank=True)
    avatar_color = models.CharField(max_length=7, default=random_color)

    def save(self, *args, **kwargs):
        if not self.display_name:
            self.display_name = self.username[:40]
        super().save(*args, **kwargs)
