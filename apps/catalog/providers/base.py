"""Provider adapter primitives: ``TrackDTO``, a hardened HTTP client and media URL validation."""

import json
from dataclasses import dataclass, field
from urllib.parse import urlparse

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter

MAX_BODY_BYTES = 1024 * 1024
PER_CALL_TIMEOUT_S = 3.5

# Exact hosts from docs/spikes.md (no wildcards). Audius stream URLs are always stored on the
# gateway host; its redirects land on the hosts that CSP media-src lists explicitly.
AUDIUS_MEDIA_HOSTS = frozenset({"api.audius.co"})
ITUNES_MEDIA_SUFFIXES = (".itunes.apple.com", ".mzstatic.com")
API_HOSTS = frozenset({"api.audius.co", "itunes.apple.com", "www.googleapis.com"})


class UnsafeURL(ValueError):
    pass


@dataclass
class TrackDTO:
    source: str
    external_id: str
    title: str
    artist: str
    album: str = ""
    genre: str = ""
    release_year: int | None = None
    explicit: bool = False
    artwork_url: str = ""
    preview_url: str | None = None
    stream_url: str | None = None
    duration_ms: int = 0
    popularity: int = 0
    provider_moods: list[str] = field(default_factory=list)
    provider_bpm: int | None = None
    query: str = ""


_session = requests.Session()
_session.mount("https://", HTTPAdapter(pool_connections=4, pool_maxsize=20, max_retries=0))


def _host(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise UnsafeURL(f"Only https URLs are allowed: {url!r}")
    return parsed.hostname.lower()


def is_api_host(host: str) -> bool:
    return host in API_HOSTS or host.endswith(".audius.co")


def safe_get(url: str, params: dict | None = None, timeout: float = PER_CALL_TIMEOUT_S):
    """GET JSON from an allow-listed https host with no redirects and a 1 MB body cap."""
    host = _host(url)
    if not is_api_host(host):
        raise UnsafeURL(f"Host not allow-listed: {host}")
    with _session.get(
        url,
        params=params,
        timeout=timeout,
        stream=True,
        allow_redirects=False,
        headers={"Accept": "application/json"},
    ) as response:
        if response.is_redirect or response.status_code in (301, 302, 303, 307, 308):
            raise UnsafeURL(f"Upstream redirect refused ({response.status_code})")
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_content(64 * 1024):
            body.extend(chunk)
            if len(body) > MAX_BODY_BYTES:
                raise UnsafeURL("Upstream response exceeded 1 MB")
        return json.loads(bytes(body) or b"null")


def validate_media_url(url: str | None, source: str) -> str | None:
    """Return the URL if it is safe to store/render for this source, else ``None``."""
    if not url:
        return None
    try:
        host = _host(url)
    except UnsafeURL:
        return None
    if source == "AUDIUS" and host in AUDIUS_MEDIA_HOSTS:
        return url[:500]
    if source == "ITUNES" and host.endswith(ITUNES_MEDIA_SUFFIXES):
        return url[:500]
    return None


def enabled_providers() -> list:
    from apps.catalog.providers import audius, itunes

    providers = [audius]
    if settings.SYNCQ["ITUNES_ENABLED"]:
        providers.append(itunes)
    return providers
