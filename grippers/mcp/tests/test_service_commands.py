import threading
import time

import pytest
from fakes.gripper import LATCHED, LATCHED_BUT_UNREACHABLE, MockGripperBackend, instant, service_of

from robotiq_mcp.backend import BackendHealth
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


def test_a_recovery_waits_for_a_motion_under_way(blocked_motion):
    gripper, service = blocked_motion
    gripper.current_health = LATCHED
    recoverer = threading.Thread(target=service.recover, args=(GRIPPER_NAME,), daemon=True)
    recoverer.start()
    recoverer.join(0.1)

    assert recoverer.is_alive()
    assert gripper.recoveries == 0


def test_recovery_is_refused_while_no_fault_is_latched():
    gripper = MockGripperBackend()

    result = service_of(gripper).recover(GRIPPER_NAME)

    assert (result.outcome, gripper.recoveries) == ("refused", 0)
    assert "gripper_open or gripper_close" in result.detail


def test_recovery_is_refused_when_the_gripper_cannot_be_reached():
    gripper = MockGripperBackend(health=LATCHED_BUT_UNREACHABLE)

    result = service_of(gripper).recover(GRIPPER_NAME)

    assert (result.outcome, gripper.recoveries) == ("refused", 0)
    assert "not reachable" in result.detail


def test_recovery_runs_for_a_latched_fault():
    gripper = MockGripperBackend(health=LATCHED)

    result = service_of(gripper).recover(GRIPPER_NAME)

    assert (result.outcome, gripper.recoveries) == ("recovered", 1)
    assert result.backend == "mock"


class SlowRecoveryGripper(MockGripperBackend):
    def recover(self):
        time.sleep(0.05)
        return super().recover()


def test_two_recoveries_asked_at_once_run_one_since_the_second_finds_no_fault():
    gripper = SlowRecoveryGripper(health=LATCHED)
    service = service_of(gripper)
    askers = [threading.Thread(target=service.recover, args=(GRIPPER_NAME,)) for _ in range(2)]

    for asker in askers:
        asker.start()
    for asker in askers:
        asker.join()

    assert gripper.recoveries == 1


def test_a_recovery_asked_while_the_link_is_down_says_not_reachable_even_with_no_fault():
    gripper = MockGripperBackend(health=BackendHealth(False, True, None, False))

    result = service_of(gripper).recover(GRIPPER_NAME)

    assert result.outcome == "refused"
    assert "not reachable" in result.detail


def test_a_recovery_refused_on_a_link_that_is_down_says_an_earlier_request_may_still_be_in_force():
    result = service_of(MockGripperBackend(health=LATCHED_BUT_UNREACHABLE)).recover(GRIPPER_NAME)

    assert "still in force" in result.detail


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


def test_a_recovery_that_raises_does_not_leave_the_gripper_locked():
    gripper = MockGripperBackend(health=LATCHED, sleep_fn=instant)
    real = gripper.recover
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("transport error")
        return real()

    gripper.recover = flaky
    service = service_of(gripper)
    with pytest.raises(RuntimeError):
        service.recover(GRIPPER_NAME)
    done = threading.Event()
    threading.Thread(target=lambda: (service.recover(GRIPPER_NAME), done.set()), daemon=True).start()

    assert done.wait(2)
