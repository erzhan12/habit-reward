"""File-based cache whose counters survive parallel requests (issue #208)."""

import os
from collections.abc import Iterator
from contextlib import contextmanager

from django.core.cache.backends.base import DEFAULT_TIMEOUT
from django.core.cache.backends.filebased import FileBasedCache
from django.core.files import locks


class AtomicFileBasedCache(FileBasedCache):
    """``FileBasedCache`` with atomic ``add`` and ``incr``, the calls django-ratelimit makes.

    Django reads the value and writes it back in two steps, so parallel requests
    overwrite each other's increments and get past the limit. One lock file covers
    all keys; it works between threads and between processes on one machine.
    """

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self._createdir()
        # Opened on every call: flock() excludes other open files, not other threads.
        with open(os.path.join(self._dir, "counters.lock"), "ab") as lock_file:
            locks.lock(lock_file, locks.LOCK_EX)
            try:
                yield
            finally:
                locks.unlock(lock_file)

    def add(self, key, value, timeout=DEFAULT_TIMEOUT, version=None) -> bool:
        """Store the value only if the key is absent; only one caller gets True."""
        with self._locked():
            return super().add(key, value, timeout, version)

    def incr(self, key, delta=1, version=None) -> int:
        """Add delta without losing parallel increments; ValueError if the key is absent."""
        with self._locked():
            return super().incr(key, delta, version)
