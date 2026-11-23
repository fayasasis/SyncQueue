import re
import unicodedata

_WHITESPACE = re.compile(r"\s+")


def ascii_fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    return normalized.encode("ascii", "ignore").decode("ascii").casefold()


def collapse_ws(value: str) -> str:
    return _WHITESPACE.sub(" ", value).strip()
