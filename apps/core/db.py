import functools
import random
import time

from django.db import OperationalError

DEADLOCK_CODES = {1213, 1205}  # MySQL deadlock / lock wait timeout


def retry_on_deadlock(fn):
    """Retry a whole transaction once on a MySQL deadlock. Wrap *outside* ``atomic()``."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        for attempt in range(2):
            try:
                return fn(*args, **kwargs)
            except OperationalError as exc:
                if exc.args and exc.args[0] in DEADLOCK_CODES and attempt == 0:
                    time.sleep(0.02 + random.random() * 0.05)
                    continue
                raise
        return None  # pragma: no cover - loop always returns or raises

    return wrapper
