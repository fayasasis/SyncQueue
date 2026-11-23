import pytest

from apps.core.tests.utils import run_concurrently


def test_run_concurrently_returns_results_in_input_order():
    assert run_concurrently(lambda index: index * 2, 4) == [0, 2, 4, 6]


def test_run_concurrently_returns_worker_exceptions():
    def maybe_fail(index):
        if index == 1:
            raise ValueError("failed")
        return index

    results = run_concurrently(maybe_fail, 2)

    assert results[0] == 0
    assert isinstance(results[1], ValueError)


def test_run_concurrently_rejects_empty_worker_sets():
    with pytest.raises(ValueError, match="at least one"):
        run_concurrently(lambda index: index, 0)
