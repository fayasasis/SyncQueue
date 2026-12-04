from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parents[2]
env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "apps.core.apps.CoreConfig",
    "apps.accounts.apps.AccountsConfig",
    "apps.rooms.apps.RoomsConfig",
    "apps.catalog.apps.CatalogConfig",
    "apps.queue_eng.apps.QueueEngConfig",
    "apps.ai_dj.apps.AiDjConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "apps.core.middleware.RequestIdMiddleware",
    "apps.core.middleware.ServerTimingMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.security.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "syncqueue.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]
WSGI_APPLICATION = "syncqueue.wsgi.application"
ASGI_APPLICATION = "syncqueue.asgi.application"

DATABASES = {
    "default": {
        **env.db("DATABASE_URL"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {
            "charset": "utf8mb4",
            "isolation_level": "read committed",
            "init_command": "SET sql_mode='STRICT_TRANS_TABLES', time_zone='+00:00'",
        },
    }
}
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
LOGIN_URL = "/login"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 14 * 24 * 60 * 60
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
CSRF_FAILURE_VIEW = "apps.core.views.csrf_failure"

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# Exact media hosts verified in docs/spikes.md; re-probe before changing (no wildcards).
CSP_MEDIA_HOSTS = env.list(
    "CSP_MEDIA_HOSTS",
    default=[
        "https://api.audius.co",
        "https://creatornode.audius.co",
        "https://validator.eeba4a6ca56a0d87af802270217c2a51.r2.cloudflarestorage.com",
    ],
)
CSP_ARTWORK_HOSTS = env.list("CSP_ARTWORK_HOSTS", default=[])

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "suggest": "120/min",
        "search": "20/min",
        "vote": "60/min",
        "skip": "20/min",
        "react": "40/min",
        "chat": "20/min",
        "state": "120/min",
        "join": "10/min",
        "create_room": "5/hour",
        "login": "10/min",
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "SyncQueue API",
    "DESCRIPTION": (
        "Synchronized group listening rooms. Session auth (cookie) + CSRF header on writes. "
        "Every error uses the envelope `{error: {code, message, details}}`."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",
        "apps.core.openapi.add_error_envelope",
    ],
}

SYNCQ = {
    "SEARCH_CACHE_TTL_H": env.int("SEARCH_CACHE_TTL_H", default=24),
    "ACTIVE_WINDOW_S": env.int("ACTIVE_WINDOW_S", default=30),
    "HEARTBEAT_WRITE_S": env.int("HEARTBEAT_WRITE_S", default=10),
    "LLM_ENABLED": env.bool("LLM_ENABLED", default=False),
    "LLM_BASE_URL": env("LLM_BASE_URL", default=""),
    "LLM_API_KEY": env("LLM_API_KEY", default=""),
    "LLM_MODEL": env("LLM_MODEL", default=""),
    "LLM_RPM": env.int("LLM_RPM", default=12),
    "LLM_RPD": env.int("LLM_RPD", default=900),
    "LLM_TIMEOUT_S": env.float("LLM_TIMEOUT_S", default=4.0),
    # Off until Apple's preview/artwork terms are cleared for SyncQueue (docs/spikes.md).
    "ITUNES_ENABLED": env.bool("ITUNES_ENABLED", default=False),
    "ITUNES_RPM": env.int("ITUNES_RPM", default=18),
    "ITUNES_COUNTRY": env("ITUNES_COUNTRY", default="IN"),
    "AUDIUS_APP_NAME": env("AUDIUS_APP_NAME", default="SyncQueue"),
    "AUDIUS_API_KEY": env("AUDIUS_API_KEY", default=""),
    # Audius artwork is served from arbitrary validator hosts; render a local placeholder instead.
    "PROVIDER_ARTWORK_ENABLED": env.bool("PROVIDER_ARTWORK_ENABLED", default=False),
    "YOUTUBE_ENABLED": env.bool("YOUTUBE_ENABLED", default=False),
    "YOUTUBE_API_KEY": env("YOUTUBE_API_KEY", default=""),
    "YOUTUBE_DAILY_UNITS": env.int("YOUTUBE_DAILY_UNITS", default=9000),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "apps.core.logging.JsonFormatter"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "json"},
    },
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}
