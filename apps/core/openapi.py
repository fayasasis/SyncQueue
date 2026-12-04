"""drf-spectacular hooks: shared error envelope on every operation, tags by area (§8)."""

ERROR_STATUSES = {
    "400": "Validation error (VALIDATION_ERROR)",
    "401": "Not authenticated (NOT_AUTHENTICATED)",
    "403": "NOT_A_MEMBER, FORBIDDEN_ROLE or CSRF_FAILED",
    "404": "Not found (NOT_FOUND)",
    "409": "ROOM_ENDED, STALE_TRACK or DUPLICATE_IN_QUEUE",
    "422": "QUEUE_CAP_REACHED, SELF_VOTE, PIN_LIMIT or NOT_PLAYABLE",
    "429": "Throttled (THROTTLED) — abusive client rates only, never upstream limits",
}
ERROR_SCHEMA = {
    "type": "object",
    "required": ["error"],
    "properties": {
        "error": {
            "type": "object",
            "required": ["code", "message", "details"],
            "properties": {
                "code": {"type": "string", "example": "QUEUE_CAP_REACHED"},
                "message": {"type": "string", "example": "You already have 5 tracks queued."},
                "details": {"type": "object", "additionalProperties": True, "example": {"cap": 5}},
            },
        }
    },
}
TAGS = [
    ("/api/auth/", "auth"),
    ("/api/rooms/{code}/queue/", "queue"),
    ("/api/rooms/{code}/skip-vote/", "queue"),
    ("/api/rooms/{code}/crates/", "queue"),
    ("/api/queue-items/", "queue"),
    ("/api/rooms/{code}/recap/", "ai"),
    ("/api/rooms/", "rooms"),
    ("/api/catalog/", "catalog"),
]


def _tag(path: str) -> str:
    return next((tag for prefix, tag in TAGS if path.startswith(prefix)), "ops")


def add_error_envelope(result, generator, request, public):
    components = result.setdefault("components", {}).setdefault("schemas", {})
    components["ErrorEnvelope"] = ERROR_SCHEMA
    ref = {"$ref": "#/components/schemas/ErrorEnvelope"}
    for path, operations in result.get("paths", {}).items():
        for method, operation in operations.items():
            if not isinstance(operation, dict) or "responses" not in operation:
                continue
            operation["tags"] = [_tag(path)]
            public_auth = path in ("/api/auth/csrf/", "/api/auth/login/", "/api/auth/register/")
            for status, description in ERROR_STATUSES.items():
                if status == "401" and public_auth:
                    continue
                if status in ("400", "422") and method == "get" and "suggest" not in path:
                    continue
                operation["responses"].setdefault(
                    status,
                    {"description": description, "content": {"application/json": {"schema": ref}}},
                )
    result["tags"] = [
        {"name": "auth", "description": "Session auth and profile"},
        {"name": "rooms", "description": "Room lifecycle, state polling, playback and roles"},
        {"name": "queue", "description": "Queueing, votes, quorum skip and shared crates"},
        {"name": "catalog", "description": "Suggest, four-layer smart search, playlists, tracks"},
        {"name": "ai", "description": "Session Vibe Recap and badges"},
        {"name": "ops", "description": "Schema and docs"},
    ]
    return result
