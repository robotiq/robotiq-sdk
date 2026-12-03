import threading
from types import SimpleNamespace

HANG_CAP_S = 30


class LockWatch:
    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._blocked = 0

    def namespace(self) -> SimpleNamespace:
        return SimpleNamespace(Lock=lambda: WatchedLock(self))

    def count_blocked_caller(self) -> None:
        with self._changed:
            self._blocked += 1
            self._changed.notify_all()

    def wait_until_blocked(self, callers: int) -> bool:
        with self._changed:
            return self._changed.wait_for(lambda: self._blocked >= callers, HANG_CAP_S)


class WatchedLock:
    def __init__(self, watch: LockWatch) -> None:
        self._lock = threading.Lock()
        self._watch = watch

    def __enter__(self) -> "WatchedLock":
        if not self._lock.acquire(blocking=False):
            self._watch.count_blocked_caller()
            self._lock.acquire()
        return self

    def __exit__(self, *_exception: object) -> None:
        self._lock.release()
