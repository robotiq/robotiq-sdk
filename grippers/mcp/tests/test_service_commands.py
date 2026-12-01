import threading
import time

import pytest
from fakes.gripper import (
    MockGripperBackend,
    instant,
    service_of,
)

from robotiq_mcp.config import GRIPPER_NAME


@pytest.fixture
def blocked_motion():
    started, release = threading.Event(), threading.Event()

    def block(_seconds):
        started.set()
        release.wait(5)

    gripper = MockGripperBackend(sleep_fn=block)
    service = service_of(gripper)
    mover = threading.Thread(target=service.close_fully, args=(GRIPPER_NAME,))
    mover.start()
    assert started.wait(5)
    yield gripper, service
    release.set()
    mover.join()


def test_motions_asked_at_once_never_run_together():
    gripper = MockGripperBackend(sleep_fn=lambda _seconds: time.sleep(0.02))
    service = service_of(gripper)
    askers = [threading.Thread(target=service.close_fully, args=(GRIPPER_NAME,)) for _ in range(4)]

    for asker in askers:
        asker.start()
    for asker in askers:
        asker.join()

    assert len(gripper.calls) == 4
    assert gripper.max_concurrent_moves == 1


def test_a_read_does_not_wait_for_a_motion_under_way(blocked_motion):
    _gripper, service = blocked_motion
    asked_at = time.monotonic()

    service.get_state(GRIPPER_NAME)
    service.get_health(GRIPPER_NAME)

    assert time.monotonic() - asked_at < 1


def test_a_motion_that_raises_does_not_leave_the_gripper_locked():
    gripper = MockGripperBackend(sleep_fn=instant)
    real = gripper.move_to
    attempts = []

    def flaky(*arguments):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("transport error")
        return real(*arguments)

    gripper.move_to = flaky
    service = service_of(gripper)
    with pytest.raises(RuntimeError):
        service.close_fully(GRIPPER_NAME)
    done = threading.Event()
    threading.Thread(target=lambda: (service.close_fully(GRIPPER_NAME), done.set()), daemon=True).start()

    assert done.wait(2)
