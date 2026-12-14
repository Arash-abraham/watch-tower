"""Concurrency and target-count limits for a run."""

from __future__ import annotations

import threading


class ResourceLimiter:
    def __init__(self, *, max_concurrency: int, max_targets: int):
        self.max_concurrency = max(1, int(max_concurrency))
        self.max_targets = max(1, int(max_targets))
        self._semaphore = threading.BoundedSemaphore(self.max_concurrency)
        self.targets_seen = 0

    def admit_target(self) -> bool:
        """Atomically admit one target; False when the quota is exhausted."""
        if self.targets_seen >= self.max_targets:
            return False
        self.targets_seen += 1
        return True

    def __enter__(self):
        self._semaphore.acquire()
        return self

    def __exit__(self, exc_type, exc, tb):
        self._semaphore.release()
        return False


class MaxTargetsExceeded(RuntimeError):
    pass
