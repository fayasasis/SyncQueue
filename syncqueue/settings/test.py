from .base import *  # noqa: F403

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "syncqueue-tests",
    }
}
SYNCQ = {**SYNCQ, "LLM_ENABLED": False}  # noqa: F405
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {
        "suggest": "10000/min",
        "search": "10000/min",
        "vote": "10000/min",
        "skip": "10000/min",
        "react": "10000/min",
        "chat": "10000/min",
        "state": "10000/min",
        "join": "10000/min",
        "create_room": "10000/hour",
        "login": "10000/min",
    },
}
