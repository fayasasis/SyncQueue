"""Content-Security-Policy and related headers (§10). No extra dependency.

Provider hosts are the exact allow-list from docs/spikes.md (never wildcards). YouTube hosts are
added only when ``YOUTUBE_ENABLED``; provider artwork hosts only when explicitly configured.
"""

from django.conf import settings

DOCS_PREFIX = "/api/docs/"
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


def build_policy() -> str:
    s = settings.SYNCQ
    youtube = s["YOUTUBE_ENABLED"]
    script = ["'self'", *(["https://www.youtube.com", "https://s.ytimg.com"] if youtube else [])]
    img = ["'self'", "data:", "blob:", *(["https://i.ytimg.com"] if youtube else [])]
    if s["PROVIDER_ARTWORK_ENABLED"]:
        img += list(settings.CSP_ARTWORK_HOSTS)
    media = ["'self'", "blob:", *settings.CSP_MEDIA_HOSTS]
    directives = {
        "default-src": ["'self'"],
        "script-src": script,
        "style-src": ["'self'"],
        "img-src": img,
        "media-src": media,
        "connect-src": ["'self'"],
        "font-src": ["'self'"],
        "frame-src": ["https://www.youtube.com"] if youtube else ["'none'"],
        "frame-ancestors": ["'none'"],
        "base-uri": ["'self'"],
        "form-action": ["'self'"],
        "object-src": ["'none'"],
    }
    return "; ".join(f"{k} {' '.join(v)}" for k, v in directives.items())


# Swagger UI (dev/ops tool) ships its assets from jsDelivr with an inline bootstrap script.
DOCS_POLICY = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: "
    "https://cdn.jsdelivr.net; connect-src 'self'; frame-ancestors 'none'; object-src 'none'"
)


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.policy = build_policy()

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith(DOCS_PREFIX):
            policy = DOCS_POLICY
        elif request.path.startswith("/admin/"):
            policy = None  # Django admin manages its own assets; still gets the other headers
        else:
            policy = self.policy if not settings.DEBUG else build_policy()
        header = "Content-Security-Policy"
        if policy and header not in response:
            response[header] = policy
        response.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        response.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        return response
