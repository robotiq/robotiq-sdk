import threading

import pytest
from fakes.gripper import INACTIVE, LATCHED, LATCHED_BUT_UNREACHABLE, MockGripperBackend, instant, service_of
from fakes.locks import HANG_CAP_S

from robotiq_mcp.backend import HEALTH_HOLDS_THE_ADVICE, BackendHealth
from robotiq_mcp.defaults import GRIPPER_NAME


@pytest.fixture
def blocked_motion(lock_watch):
    started, release = threading.Event(), threading.Event()

    def block(_seconds):
        started.set()
        release.wait(HANG_CAP_S)

    gripper = MockGripperBackend(sleep_fn=block)
    service = service_of(gripper)
    mover = threading.Thread(target=service.close_fully, args=(GRIPPER_NAME,))
    mover.start()
    assert started.wait(HANG_CAP_S)
    yield gripper, service, mover, release
    release.set()
    mover.join(HANG_CAP_S)


def test_motions_asked_at_once_never_run_together(blocked_motion, lock_watch):
    gripper, service, mover, release = blocked_motion
    askers = [threading.Thread(target=service.close_fully, args=(GRIPPER_NAME,)) for _ in range(3)]

    for asker in askers:
        asker.start()
    assert lock_watch.wait_until_blocked(3)
    release.set()
    for asker in (mover, *askers):
        asker.join(HANG_CAP_S)

    assert len(gripper.calls) == 4
    assert gripper.max_concurrent_moves == 1


def test_a_read_does_not_wait_for_a_motion_under_way(blocked_motion):
    _gripper, service, mover, release = blocked_motion

    service.get_state(GRIPPER_NAME)
    service.get_health(GRIPPER_NAME)

    assert mover.is_alive() and not release.is_set()


def test_a_recovery_waits_for_a_motion_under_way(blocked_motion, lock_watch):
    gripper, service, mover, release = blocked_motion
    gripper.current_health = LATCHED
    recoverer = threading.Thread(target=service.recover, args=(GRIPPER_NAME,))
    recoverer.start()
    assert lock_watch.wait_until_blocked(1)

    assert gripper.recoveries == 0
    release.set()
    recoverer.join(HANG_CAP_S)
    mover.join(HANG_CAP_S)

    assert gripper.recoveries == 1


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


def test_two_recoveries_asked_at_once_run_one_since_the_second_finds_no_fault(lock_watch):
    started, release = threading.Event(), threading.Event()

    class SlowRecoveryGripper(MockGripperBackend):
        def recover(self):
            started.set()
            release.wait(HANG_CAP_S)
            return super().recover()

    gripper = SlowRecoveryGripper(health=LATCHED)
    service = service_of(gripper)
    first = threading.Thread(target=service.recover, args=(GRIPPER_NAME,))
    second = threading.Thread(target=service.recover, args=(GRIPPER_NAME,))

    first.start()
    assert started.wait(HANG_CAP_S)
    second.start()
    assert lock_watch.wait_until_blocked(1)
    release.set()
    first.join(HANG_CAP_S)
    second.join(HANG_CAP_S)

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

    assert done.wait(HANG_CAP_S)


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

    assert done.wait(HANG_CAP_S)


def test_an_activation_runs_for_a_gripper_that_is_not_active():
    gripper = MockGripperBackend(health=INACTIVE)

    result = service_of(gripper).activate(GRIPPER_NAME)

    assert (result.outcome, gripper.activations, result.backend) == ("activated", 1, "mock")


def test_an_activation_is_refused_when_the_gripper_cannot_be_reached():
    gripper = MockGripperBackend(health=LATCHED_BUT_UNREACHABLE)

    result = service_of(gripper).activate(GRIPPER_NAME)

    assert (result.outcome, gripper.activations) == ("refused", 0)
    assert "not reachable" in result.detail
    assert "still in force" in result.detail


def test_an_activation_is_refused_while_a_major_fault_is_latched_and_points_to_the_health_not_the_recovery():
    gripper = MockGripperBackend(health=LATCHED)

    result = service_of(gripper).activate(GRIPPER_NAME)

    assert (result.outcome, gripper.activations) == ("refused", 0)
    assert HEALTH_HOLDS_THE_ADVICE in result.detail
    assert "gripper_recover" not in result.detail


def test_an_activation_waits_for_a_motion_under_way(blocked_motion, lock_watch):
    gripper, service, mover, release = blocked_motion
    activator = threading.Thread(target=service.activate, args=(GRIPPER_NAME,))
    activator.start()
    assert lock_watch.wait_until_blocked(1)

    assert gripper.activations == 0
    release.set()
    activator.join(HANG_CAP_S)
    mover.join(HANG_CAP_S)

    assert gripper.activations == 1
