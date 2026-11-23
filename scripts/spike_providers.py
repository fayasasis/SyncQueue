import json
import os
from urllib.parse import urlparse

import requests

TIMEOUT = (5, 15)
ORIGIN = "http://localhost:8000"


def host(url: str | None) -> str | None:
    return urlparse(url).hostname if url else None


def probe_itunes() -> dict:
    response = requests.get(
        "https://itunes.apple.com/search",
        params={
            "term": "malayalam romantic",
            "country": "IN",
            "media": "music",
            "entity": "song",
            "limit": 5,
        },
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    results = response.json().get("results", [])
    first = results[0] if results else {}
    preview_url = first.get("previewUrl")
    cors = {}
    if preview_url:
        head = requests.head(
            preview_url,
            headers={"Origin": ORIGIN},
            timeout=TIMEOUT,
            allow_redirects=False,
        )
        cors = {
            "status": head.status_code,
            "access_control_allow_origin": head.headers.get("Access-Control-Allow-Origin"),
            "redirect_host": host(head.headers.get("Location")),
        }
    return {
        "status": response.status_code,
        "result_count": len(results),
        "fields": sorted(first),
        "preview_host": host(preview_url),
        "artwork_host": host(first.get("artworkUrl100")),
        "track_time_millis_present": "trackTimeMillis" in first,
        "primary_genre_present": "primaryGenreName" in first,
        "preview_cors": cors,
    }


def probe_audius() -> dict:
    headers = {}
    api_key = os.environ.get("AUDIUS_API_KEY")
    if api_key:
        headers["x-api-key"] = api_key

    discovery = requests.get("https://api.audius.co", headers=headers, timeout=TIMEOUT)
    discovery.raise_for_status()
    discovery_data = discovery.json()
    hosts = discovery_data.get("data", [])
    api_host = hosts[0] if isinstance(hosts, list) and hosts else "https://api.audius.co"

    response = requests.get(
        f"{api_host.rstrip('/')}/v1/tracks/search",
        params={"query": "lofi", "app_name": "SyncQueue", "limit": 5},
        headers=headers,
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    tracks = response.json().get("data", [])
    first = next(
        (track for track in tracks if track.get("is_streamable")), tracks[0] if tracks else {}
    )
    user = first.get("user") or {}
    artwork = first.get("artwork") or {}
    stream_cors = {}
    if first.get("id"):
        stream = requests.get(
            f"{api_host.rstrip('/')}/v1/tracks/{first['id']}/stream",
            params={"app_name": "SyncQueue"},
            headers={**headers, "Origin": ORIGIN, "Range": "bytes=0-0"},
            timeout=TIMEOUT,
            allow_redirects=False,
            stream=True,
        )
        try:
            stream_cors = {
                "status": stream.status_code,
                "access_control_allow_origin": stream.headers.get("Access-Control-Allow-Origin"),
                "redirect_host": host(stream.headers.get("Location")),
                "error_excerpt": (
                    stream.raw.read(300, decode_content=True).decode("utf-8", "replace")
                    if stream.status_code >= 400
                    else None
                ),
            }
        finally:
            stream.close()
    return {
        "discovery_status": discovery.status_code,
        "discovered_hosts": hosts,
        "search_status": response.status_code,
        "result_count": len(tracks),
        "fields": sorted(first),
        "is_streamable": first.get("is_streamable"),
        "is_stream_gated": first.get("is_stream_gated"),
        "user_name_present": "name" in user,
        "artwork_host": host(artwork.get("150x150")),
        "stream_cors": stream_cors,
    }


def main() -> None:
    findings = {}
    for name, probe in (("itunes", probe_itunes), ("audius", probe_audius)):
        try:
            findings[name] = probe()
        except requests.RequestException as exc:
            findings[name] = {"error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(findings, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
