from collections.abc import Callable
from threading import Barrier, Thread

from django.db import connection


def run_concurrently[T](fn: Callable[[int], T], n: int) -> list[T | Exception]:
    if n < 1:
        raise ValueError("n must be at least one.")

    barrier = Barrier(n)
    results: list[T | Exception | None] = [None] * n

    def run(index: int) -> None:
        try:
            barrier.wait()
            results[index] = fn(index)
        except Exception as exc:
            results[index] = exc
        finally:
            connection.close()

    threads = [Thread(target=run, args=(index,)) for index in range(n)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results
