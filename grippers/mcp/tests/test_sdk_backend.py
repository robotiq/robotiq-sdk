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


def test_a_state_read_on_a_gripper_that_is_not_active_says_so(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(active=False))

    state = backend.read_state()

    assert (state.opening_mm, state.object_detected) == (None, None)
    assert "not activated" in state.detail
