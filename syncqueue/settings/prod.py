from .base import *  # noqa: F403

DEBUG = False
SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE", default=True)  # noqa: F405
CSRF_COOKIE_SECURE = env.bool("CSRF_COOKIE_SECURE", default=True)  # noqa: F405
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)  # noqa: F405
SECURE_HSTS_SECONDS = 31_536_000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "apps.core.storage.ModuleManifestStaticFilesStorage"},
}
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]  # container/nginx health checks hit plain HTTP

# Managed MySQL (e.g. Azure Flexible Server) requires TLS: set MYSQL_SSL_CA to the CA bundle path.
if env("MYSQL_SSL_CA", default=""):  # noqa: F405
    DATABASES["default"]["OPTIONS"]["ssl"] = {"ca": env("MYSQL_SSL_CA")}  # noqa: F405
