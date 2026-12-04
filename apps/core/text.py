import re
import unicodedata

_WHITESPACE = re.compile(r"\s+")


def ascii_fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    return normalized.encode("ascii", "ignore").decode("ascii").casefold()


def collapse_ws(value: str) -> str:
    return _WHITESPACE.sub(" ", value).strip()


def strip_punct(value: str, keep: str = "") -> str:
    """Replace Unicode punctuation/symbols with spaces; keeps letters, combining marks
    (needed for Indic scripts, unlike regex ``\\w``) and digits."""
    return "".join(
        " " if unicodedata.category(ch)[0] in "PS" and ch not in keep else ch for ch in value
    )
