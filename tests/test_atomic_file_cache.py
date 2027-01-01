"""Rate-limit counters must not lose parallel requests (issue #208)."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import pytest
from django.conf import settings
from django.test import RequestFactory
from django.utils.module_loading import import_string
from django_ratelimit.core import is_ratelimited

THREADS = 16
ROUNDS = 10


@pytest.fixture
def cache(tmp_path):
    """The configured cache backend, in a directory of its own."""
    return import_string(settings.CACHES["default"]["BACKEND"])(str(tmp_path), {})


def _in_parallel(call) -> list:
    barrier = Barrier(THREADS)

    def run(_):
        barrier.wait()
        return call()

    with ThreadPoolExecutor(THREADS) as pool:
        return list(pool.map(run, range(THREADS)))


def test_parallel_increments_are_all_counted(cache):
    cache.set("counter", 0)
    for _ in range(ROUNDS):
        _in_parallel(lambda: cache.incr("counter"))
    assert cache.get("counter") == THREADS * ROUNDS


def test_only_one_parallel_add_wins(cache):
    for number in range(ROUNDS):
        assert _in_parallel(lambda: cache.add(f"key{number}", 1)).count(True) == 1


def test_incr_of_a_missing_key_fails_and_releases_the_lock(cache):
    with pytest.raises(ValueError):
        cache.incr("missing")
    assert cache.add("missing", 1)
    assert cache.incr("missing") == 2


def test_incr_keeps_the_expiry_of_the_entry(cache):
    with patch("time.time", return_value=1000.0):
        cache.add("hourly", 1, timeout=3600)
        cache.add("forever", 1, timeout=None)
    with patch("time.time", return_value=4500.0):
        assert cache.incr("hourly") == 2
        assert cache.incr("forever") == 2
    with patch("time.time", return_value=4601.0):
        with pytest.raises(ValueError):
            cache.incr("hourly")
        assert cache.add("hourly", 1)
        assert cache.get("forever") == 2


def test_burst_does_not_exceed_the_rate_limit(tmp_path, settings):
    settings.CACHES = {"default": {**settings.CACHES["default"], "LOCATION": str(tmp_path)}}
    request = RequestFactory().post("/")

    def limited() -> bool:
        return is_ratelimited(request, group="burst", key="ip", rate="5/h", increment=True)

    assert _in_parallel(limited).count(False) == 5
