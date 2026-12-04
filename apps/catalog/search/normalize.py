import hashlib

from apps.catalog.search.parser import ParsedQuery

MAX_KEY_LEN = 255


def canonical_key(p: ParsedQuery) -> str:
    """Word-order-independent cache key (FR-1.3)."""
    parts: list[str] = []
    if p.quoted:
        parts.append(f"q:{p.quoted}")
    if p.by_artist:
        parts.append(f"by:{p.by_artist}")
    for name, values in (
        ("lang", p.languages),
        ("mood", p.moods),
        ("genre", p.genres),
        ("scene", p.scenes),
    ):
        if values:
            parts.append(f"{name}:{','.join(sorted(values))}")
    if p.year_from:
        parts.append(f"year:{p.year_from}-{p.year_to}")
    parts.append(f"n:{p.limit}")
    if p.tokens:
        parts.append(f"tok:{','.join(sorted(p.tokens))}")
    key = "|".join(parts)
    if len(key) <= MAX_KEY_LEN:
        return key
    return key[:200] + "#" + hashlib.sha1(key.encode()).hexdigest()[:16]
