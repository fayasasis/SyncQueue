import re
import secrets

LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # no I, O
DIGITS = "23456789"  # no 0, 1
CODE_RE = re.compile(rf"^[{LETTERS}]{{3}}[{DIGITS}]{{3}}$")


def generate() -> str:
    return "".join(secrets.choice(LETTERS) for _ in range(3)) + "".join(
        secrets.choice(DIGITS) for _ in range(3)
    )


def normalize(raw: str) -> str:
    """``"nwc-842"`` / ``" NWC 842 "`` → ``"NWC842"``."""
    return re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()[:8]


def display(code: str) -> str:
    return f"{code[:3]}-{code[3:]}"


def is_valid(code: str) -> bool:
    return bool(CODE_RE.match(code))


def allocate() -> str:
    from apps.rooms.models import Room

    for _ in range(10):
        code = generate()
        if not Room.objects.filter(code=code).exists():
            return code
    raise RuntimeError("Room code space exhausted.")
