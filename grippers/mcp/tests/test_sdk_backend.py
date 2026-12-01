import threading
import time
from types import SimpleNamespace

import pytest
import robotiq_grippers as sdk

from robotiq_mcp.sdk_backend import SdkBackend

PROFILE = sdk.profile_named("2f_85")
GRIPPER = object()


def health_of(
    reachable=True,
    active=True,
    needs_recover=False,
    gripper_fault=sdk.GripperFault.None_,
    controller_fault=sdk.ControllerFault.None_,
):
    fault = SimpleNamespace(gripper_fault=lambda: gripper_fault, controller_fault=lambda: controller_fault)
    return SimpleNamespace(reachable=reachable, active=active, needs_recover=needs_recover, fault=fault)


def state_of(opening_metres=0.04, object_detection=sdk.ObjectDetection.AtRequestedPosition):
    return SimpleNamespace(opening_metres=opening_metres, object_detection=object_detection)


@pytest.fixture
def calls(monkeypatch):
    log = SimpleNamespace(moves=[], activations=0, recoveries=0)

    def move_to(gripper, opening_metres, profile, **options):
        log.moves.append((gripper, opening_metres, profile, options))
        return SimpleNamespace(outcome=log.outcome)

    def activate(gripper):
        log.activations += 1
        return log.activation

    def recover_from_fault(gripper):
        log.recoveries += 1
        return log.recovery

    log.outcome = sdk.MotionOutcome.Reached
    log.activation = sdk.ActivationResult.Activated
    log.recovery = sdk.ActivationResult.Activated
    monkeypatch.setattr(sdk, "move_to", move_to)
    monkeypatch.setattr(sdk, "activate", activate)
    monkeypatch.setattr(sdk, "recover_from_fault", recover_from_fault)
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of())
    monkeypatch.setattr(sdk, "get_state", lambda gripper, profile: state_of())
    return log


@pytest.fixture
def backend(calls):
    return SdkBackend("2f_85", PROFILE, lambda: GRIPPER)


def test_the_ranges_come_from_the_profile_in_millimetres_without_connecting():
    connections = []
    backend = SdkBackend("2f_85", PROFILE, lambda: connections.append(1))

    assert backend.opening_range_mm() == (0.0, 85.0)
    assert backend.speed_range_mm_s() == (20.0, 150.0)
    assert connections == []


@pytest.mark.parametrize(
    ("detection", "expected"),
    [
        (sdk.ObjectDetection.DetectedWhileOpening, True),
        (sdk.ObjectDetection.DetectedWhileClosing, True),
        (sdk.ObjectDetection.AtRequestedPosition, False),
        (sdk.ObjectDetection.Moving, None),
    ],
)
def test_the_object_detection_of_the_gripper_becomes_a_flag(backend, monkeypatch, detection, expected):
    monkeypatch.setattr(sdk, "get_state", lambda gripper, profile: state_of(object_detection=detection))

    state = backend.read_state()

    assert (state.opening_mm, state.object_detected) == (pytest.approx(40.0), expected)


def test_a_state_the_profile_cannot_convert_has_no_opening(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_state", lambda gripper, profile: state_of(opening_metres=None))

    assert backend.read_state().opening_mm is None


def test_a_state_read_while_the_link_is_down_is_empty_not_stale(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(reachable=False))

    state = backend.read_state()

    assert (state.opening_mm, state.object_detected) == (None, None)
    assert "not reachable" in state.detail


def test_reading_never_activates_the_gripper(backend, calls, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(active=False))

    backend.read_state()
    backend.health()

    assert calls.activations == 0


def test_a_healthy_gripper_reports_no_fault(backend):
    health = backend.health()

    assert (health.reachable, health.active, health.fault, health.fault_needs_recover) == (True, True, None, False)


def test_the_no_communication_code_is_not_a_fault(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(gripper_fault=sdk.GripperFault.NoCommunication))

    health = backend.health()

    assert (health.fault, health.fault_needs_recover) == (None, False)


def test_a_gripper_fault_is_named_and_a_major_one_needs_a_recovery(backend, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
    )

    health = backend.health()

    assert (health.fault, health.fault_needs_recover) == ("gripper fault InternalFault", True)
    assert "gripper_recover" in health.detail


def test_an_undefined_fault_code_is_named_by_its_reserved_member(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(gripper_fault=sdk.GripperFault.Reserved1))

    assert backend.health().fault == "gripper fault Reserved1"


@pytest.mark.parametrize(
    ("fault", "needs_recover"),
    [
        (sdk.ControllerFault.EmergencyStop, True),
        (sdk.ControllerFault.Supply24VNotDetected, False),
    ],
)
def test_a_controller_fault_is_named_and_needs_a_recovery_only_when_major(backend, monkeypatch, fault, needs_recover):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(controller_fault=fault))

    health = backend.health()

    assert (health.fault, health.fault_needs_recover) == (f"controller fault {fault.name}", needs_recover)


def test_both_faults_are_reported_together(backend, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(
            gripper_fault=sdk.GripperFault.OverTemperature, controller_fault=sdk.ControllerFault.NoDeviceDetected
        ),
    )

    assert backend.health().fault == "gripper fault OverTemperature; controller fault NoDeviceDetected"


def test_a_gripper_that_is_not_active_says_the_next_motion_calibrates_it(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(active=False))

    health = backend.health()

    assert health.active is False
    assert "calibration" in health.detail
    assert "full range" in health.detail


def test_a_link_that_is_down_says_to_reconnect_the_server_after_a_replug(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(reachable=False))

    health = backend.health()

    assert health.reachable is False
    assert "stale" in health.detail
    assert "reconnect this MCP server" in health.detail


def test_the_connection_is_opened_by_the_first_call_that_needs_it_and_only_once():
    connections = []
    backend = SdkBackend("2f_85", PROFILE, lambda: connections.append(1) or sdk.make_fake_gripper())
    assert connections == []

    backend.health()
    backend.read_state()
    backend.health()

    assert connections == [1]


def test_a_failed_connection_is_tried_again_by_the_next_call():
    attempts = []

    def connect():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("port busy")
        return sdk.make_fake_gripper()

    backend = SdkBackend("2f_85", PROFILE, connect)
    with pytest.raises(RuntimeError, match="port busy"):
        backend.health()

    assert backend.health().reachable is True


def test_calls_arriving_together_share_one_connection():
    connections = []

    def connect():
        connections.append(1)
        time.sleep(0.05)
        return sdk.make_fake_gripper()

    backend = SdkBackend("2f_85", PROFILE, connect)
    askers = [threading.Thread(target=backend.read_state) for _ in range(4)]

    for asker in askers:
        asker.start()
    for asker in askers:
        asker.join()

    assert connections == [1]


def test_a_gripper_that_is_not_active_and_has_a_latched_fault_does_not_promise_a_calibration(backend, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(active=False, needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
    )

    detail = backend.health().detail

    assert "calibration" not in detail
    assert "gripper_recover" in detail


def test_a_state_read_on_a_gripper_that_is_not_active_says_so(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(active=False))

    state = backend.read_state()

    assert (state.opening_mm, state.object_detected) == (None, None)
    assert "not activated" in state.detail


def test_a_healthy_gripper_says_all_is_well(backend):
    assert "reachable, active and reports no fault" in backend.health().detail


def test_a_minor_fault_is_reported_without_asking_for_a_recovery(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(gripper_fault=sdk.GripperFault.OverTemperature))

    detail = backend.health().detail

    assert "gripper fault OverTemperature" in detail
    assert "gripper_recover" not in detail


def test_a_gripper_that_is_not_active_says_its_calibration_may_be_running(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(active=False))

    detail = backend.health().detail

    assert "still running" in detail
    assert "starts or waits for the calibration" in detail


def test_a_stale_latched_fault_on_a_link_that_is_down_does_not_invite_a_recovery(backend, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(reachable=False, needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
    )

    health = backend.health()

    assert (health.reachable, health.fault_needs_recover) == (False, True)
    assert "can try to reset it" not in health.detail
    assert "refused until the link is back" in health.detail
