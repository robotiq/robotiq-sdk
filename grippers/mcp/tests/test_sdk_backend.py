import threading
from datetime import timedelta
from types import SimpleNamespace

import pytest
import robotiq_grippers as sdk
from fakes.locks import HANG_CAP_S

from robotiq_mcp import sdk_backend
from robotiq_mcp.backend import GripperBackend
from robotiq_mcp.defaults import GRIPPER_NAME
from robotiq_mcp.errors import ConfigurationError
from robotiq_mcp.sdk_backend import SdkBackend
from robotiq_mcp.service import GripperService

PROFILE = sdk.profile_named("2f_85")
GRIPPER = object()


def health_of(
    reachable=True,
    active=True,
    needs_recover=False,
    has_major_fault=None,
    gripper_fault=sdk.GripperFault.None_,
    controller_fault=sdk.ControllerFault.None_,
):
    fault = SimpleNamespace(
        gripper_fault=lambda: gripper_fault,
        controller_fault=lambda: controller_fault,
        text=text_of(gripper_fault, controller_fault),
    )
    return SimpleNamespace(
        reachable=reachable,
        active=active,
        needs_recover=needs_recover,
        has_major_fault=needs_recover if has_major_fault is None else has_major_fault,
        fault=fault,
    )


def text_of(gripper_fault, controller_fault):
    named = []
    if gripper_fault != sdk.GripperFault.None_:
        named.append(f"gripper fault {gripper_fault.name}")
    if controller_fault != sdk.ControllerFault.None_:
        named.append(f"controller fault {controller_fault.name}")
    return "; ".join(named) or None


def state_of(opening_metres=0.04, object_detection=sdk.ObjectDetection.AtRequestedPosition):
    return SimpleNamespace(opening_metres=opening_metres, object_detection=object_detection)


@pytest.fixture(autouse=True)
def the_sdk_describes_the_faults_of_a_fake_health(monkeypatch):
    describe = sdk.describe_faults
    monkeypatch.setattr(
        sdk, "describe_faults", lambda fault: fault.text if isinstance(fault, SimpleNamespace) else describe(fault)
    )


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


def backend_with(**options):
    return SdkBackend("2f_85", PROFILE, lambda: GRIPPER, **options)


@pytest.fixture
def backend(calls):
    return backend_with()


def test_a_backend_that_never_connected_can_be_retired_and_then_refuses_every_use():
    attempts = []
    backend = SdkBackend("2f_85", PROFILE, lambda: attempts.append(1) or sdk.make_fake_gripper())

    assert backend.retire() is True

    with pytest.raises(ConfigurationError) as error:
        backend.read_state()
    assert "changed" in str(error.value)
    assert attempts == []


def test_a_backend_that_has_connected_cannot_be_retired_and_keeps_working(backend):
    backend.read_state()

    assert backend.retire() is False

    backend.read_state()


def test_a_backend_whose_connection_failed_can_still_be_retired():
    def refuse():
        raise RuntimeError("no port")

    backend = SdkBackend("2f_85", PROFILE, refuse)
    with pytest.raises(RuntimeError):
        backend.health()

    assert backend.retire() is True


def test_retiring_waits_for_the_connection_being_made_and_then_refuses():
    started, release, answers = threading.Event(), threading.Event(), []

    def connect():
        started.set()
        release.wait(HANG_CAP_S)
        return sdk.make_fake_gripper()

    backend = SdkBackend("2f_85", PROFILE, connect)
    first_call = threading.Thread(target=backend.health)
    first_call.start()
    assert started.wait(HANG_CAP_S)
    retirement = threading.Thread(target=lambda: answers.append(backend.retire()))
    retirement.start()
    release.set()
    first_call.join(HANG_CAP_S)
    retirement.join(HANG_CAP_S)

    assert answers == [False]


def test_health_of_a_gripper_that_is_not_active_and_reports_action_delayed_says_it_looks_like_a_power_cycle(
    backend, monkeypatch
):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(active=False, gripper_fault=sdk.GripperFault.ActionDelayed),
    )

    health = backend.health()

    assert health.fault == "gripper fault ActionDelayed"
    assert health.fault_needs_recover is False
    assert "powered off and on again" in health.detail


def test_the_sdk_backend_provides_what_a_backend_has_to(backend):
    assert isinstance(backend, GripperBackend)
    assert (backend.name, backend.model) == ("sdk", "2f_85")


def test_the_ranges_come_from_the_profile_in_millimetres_without_connecting():
    connections = []
    backend = SdkBackend("2f_85", PROFILE, lambda: connections.append(1))

    assert backend.opening_range_mm() == (0.0, 85.0)
    assert backend.speed_range_mm_s() == (20.0, 150.0)
    assert connections == []


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (sdk.MotionOutcome.Reached, "reached"),
        (sdk.MotionOutcome.StoppedOnObject, "stopped_on_object"),
        (sdk.MotionOutcome.TimedOut, "incomplete"),
        (sdk.MotionOutcome.NotSent, "refused"),
    ],
)
def test_each_motion_outcome_of_the_sdk_maps_to_one_of_the_server(backend, calls, outcome, expected):
    calls.outcome = outcome

    assert backend.move_to(40.0, 0.2, 150.0, 10.0).outcome == expected


def test_a_motion_is_sent_in_metres_with_the_profile_speed_effort_and_timeout(backend, calls):
    backend.move_to(40.0, 0.3, 60.0, 7.0)

    ((gripper, opening_metres, profile, options),) = calls.moves
    assert (gripper, opening_metres, profile) == (GRIPPER, 0.04, PROFILE)
    assert options == {"speed": 0.06, "effort": 0.3, "timeout": timedelta(seconds=7)}


def test_a_timeout_says_the_request_stays_in_force_and_there_is_no_stop(backend, calls):
    calls.outcome = sdk.MotionOutcome.TimedOut

    detail = backend.move_to(40.0, 0.2, 150.0, 10.0).detail

    assert "not cancelled" in detail
    assert "stays in force" in detail
    assert "no stop command" in detail
    assert "gripper_get_health" in detail


def test_a_motion_that_sent_nothing_says_so_and_has_no_final_opening(backend, calls):
    calls.outcome = sdk.MotionOutcome.NotSent

    motion = backend.move_to(40.0, 0.2, 150.0, 10.0)

    assert (motion.final_opening_mm, "Nothing was sent" in motion.detail) == (None, True)
    assert "timeout" not in motion.detail


def test_the_final_opening_is_read_back_after_a_motion(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_state", lambda gripper, profile: state_of(opening_metres=0.0387))

    assert backend.move_to(40.0, 0.2, 150.0, 10.0).final_opening_mm == pytest.approx(38.7)


def test_the_final_opening_is_unknown_when_the_link_dropped_during_the_motion(backend, calls, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(reachable=not calls.moves))
    calls.outcome = sdk.MotionOutcome.TimedOut

    assert backend.move_to(40.0, 0.2, 150.0, 10.0).final_opening_mm is None


def test_a_motion_never_activates_the_gripper_and_is_refused_when_it_is_not_active(backend, calls, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(active=False))

    motion = backend.move_to(40.0, 0.2, 150.0, 10.0)

    assert (motion.outcome, motion.final_opening_mm) == ("refused", None)
    assert (calls.activations, calls.moves) == (0, [])
    assert "ask for the activation" in motion.detail
    assert "jaws are empty and clear" in motion.detail


def test_a_gripper_that_is_active_gets_its_motion_without_an_activation(backend, calls):
    backend.move_to(40.0, 0.2, 150.0, 10.0)

    assert (calls.activations, len(calls.moves)) == (0, 1)


@pytest.mark.parametrize(
    ("health", "activation", "reason"),
    [
        (health_of(reachable=False), None, "not reachable"),
        (health_of(needs_recover=True), None, "ask for a recovery"),
        (
            health_of(has_major_fault=True, controller_fault=sdk.ControllerFault.EmergencyStop),
            None,
            "ask for a recovery",
        ),
        (health_of(active=False), None, "ask for the activation"),
    ],
    ids=["unreachable", "fault-latched", "controller-fault", "not-active"],
)
def test_a_motion_is_refused_when_the_gripper_cannot_take_it(backend, calls, monkeypatch, health, activation, reason):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health)
    calls.activation = activation

    motion = backend.move_to(40.0, 0.2, 150.0, 10.0)

    assert (motion.outcome, motion.final_opening_mm, calls.moves) == ("refused", None, [])
    assert reason in motion.detail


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


def test_a_gripper_fault_is_named_and_a_major_one_needs_a_recovery(backend, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
    )

    health = backend.health()

    assert (health.fault, health.fault_needs_recover) == ("gripper fault InternalFault", True)
    assert "ask for a recovery" in health.detail


@pytest.mark.parametrize(
    ("fault", "has_major_fault"),
    [
        (sdk.ControllerFault.EmergencyStop, True),
        (sdk.ControllerFault.Supply24VNotDetected, False),
    ],
)
def test_a_controller_fault_is_named_and_the_recovery_is_offered_when_the_sdk_says_it_is_major(
    backend, monkeypatch, fault, has_major_fault
):
    monkeypatch.setattr(
        sdk, "get_health", lambda gripper: health_of(has_major_fault=has_major_fault, controller_fault=fault)
    )

    health = backend.health()

    assert (health.fault, health.fault_needs_recover) == (f"controller fault {fault.name}", has_major_fault)


def test_both_faults_are_reported_together(backend, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(
            gripper_fault=sdk.GripperFault.OverTemperature, controller_fault=sdk.ControllerFault.NoDeviceDetected
        ),
    )

    assert backend.health().fault == "gripper fault OverTemperature; controller fault NoDeviceDetected"


def test_a_gripper_that_is_not_active_says_motions_are_refused_until_it_is_activated(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(active=False))

    health = backend.health()

    assert health.active is False
    assert "refused until it is active" in health.detail
    assert "ask for the activation" in health.detail


def test_a_link_that_is_down_says_to_reconnect_the_server_after_a_replug(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(reachable=False))

    health = backend.health()

    assert health.reachable is False
    assert "stale" in health.detail
    assert "reconnect this MCP server" in health.detail


@pytest.mark.parametrize(
    ("result", "outcome"),
    [(sdk.ActivationResult.Activated, "recovered"), (sdk.ActivationResult.Timeout, "incomplete")],
)
def test_a_recovery_reports_whether_the_handshake_completed(backend, calls, result, outcome):
    calls.recovery = result

    assert backend.recover().outcome == outcome
    assert calls.recoveries == 1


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


def test_calls_arriving_together_share_one_connection(lock_watch):
    connections, started, release = [], threading.Event(), threading.Event()

    def connect():
        connections.append(1)
        started.set()
        release.wait(HANG_CAP_S)
        return sdk.make_fake_gripper()

    backend = SdkBackend("2f_85", PROFILE, connect)
    first = threading.Thread(target=backend.read_state)
    first.start()
    assert started.wait(HANG_CAP_S)
    others = [threading.Thread(target=backend.read_state) for _ in range(3)]
    for asker in others:
        asker.start()
    assert lock_watch.wait_until_blocked(3)
    release.set()
    for asker in (first, *others):
        asker.join(HANG_CAP_S)

    assert connections == [1]


def test_end_to_end_on_the_simulated_gripper():
    backend = SdkBackend("2f_85", PROFILE, sdk.make_fake_gripper)
    service = GripperService(lambda: {GRIPPER_NAME: backend})

    assert (backend.health().reachable, backend.health().active) == (True, False)
    assert backend.read_state().opening_mm is None
    assert backend.health().active is False

    refused = service.move_to_opening(GRIPPER_NAME, 40.0)
    assert (refused.outcome, backend.health().active) == ("refused", False)

    activation = service.activate(GRIPPER_NAME)
    assert (activation.outcome, backend.health().active) == ("activated", True)
    assert service.activate(GRIPPER_NAME).detail == sdk_backend.ALREADY_ACTIVE

    middle = service.move_to_opening(GRIPPER_NAME, 40.0)
    assert (middle.outcome, middle.achieved_opening_mm) == ("reached", pytest.approx(40.0, abs=1.0))

    closed = service.close_fully(GRIPPER_NAME)
    assert (closed.outcome, closed.achieved_opening_mm) == ("reached", pytest.approx(0.0, abs=1.0))

    refusal = service.recover(GRIPPER_NAME)
    assert refusal.outcome == "refused"

    assert service.open_fully(GRIPPER_NAME, effort=5.0, speed_mm_s=1.0).outcome == "reached"


def test_an_activation_that_timed_out_says_a_calibration_may_still_run(backend, calls):
    calls.activation = sdk.ActivationResult.Timeout

    detail = backend.activate().detail

    assert "did not finish activating" in detail
    assert "may still run" in detail
    assert "earlier request" in detail


def test_a_recovery_that_timed_out_says_the_fingers_may_still_sweep(backend, calls):
    calls.recovery = sdk.ActivationResult.Timeout

    assert "may still sweep" in backend.recover().detail


@pytest.mark.parametrize(
    ("result", "outcome", "words"),
    [
        (sdk.ActivationResult.Activated, "activated", "full range"),
        (sdk.ActivationResult.AlreadyActive, "activated", "already active"),
        (sdk.ActivationResult.FaultLatched, "refused", "gripper_get_health says what can be done"),
        (sdk.ActivationResult.Timeout, "incomplete", "did not finish activating"),
    ],
)
def test_an_activation_reports_how_the_sdk_ended_it(backend, calls, result, outcome, words):
    calls.activation = result

    activation = backend.activate()

    assert (activation.outcome, calls.activations, calls.moves) == (outcome, 1, [])
    assert words in activation.detail


def test_a_gripper_that_is_not_active_and_has_a_latched_fault_does_not_promise_a_calibration(backend, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(active=False, needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
    )

    detail = backend.health().detail

    assert "calibration" not in detail
    assert "ask for a recovery" in detail


def test_a_recovery_that_leaves_the_fault_latched_is_not_reported_as_recovered(backend, calls, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
    )

    recovery = backend.recover()

    assert (recovery.outcome, calls.recoveries) == ("incomplete", 1)
    assert "InternalFault" in recovery.detail
    assert "Do not call gripper_recover again" in recovery.detail


def test_a_state_read_on_a_gripper_that_is_not_active_says_so(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(active=False))

    state = backend.read_state()

    assert (state.opening_mm, state.object_detected) == (None, None)
    assert "not activated" in state.detail


def test_every_outcome_and_detection_of_the_sdk_has_a_mapping():
    assert set(sdk_backend.OUTCOMES) == set(sdk.MotionOutcome)
    assert set(sdk_backend.DETECTIONS) == set(sdk.ObjectDetection)


@pytest.mark.parametrize(
    ("outcome", "fragment"),
    [
        (sdk.MotionOutcome.Reached, "reached the commanded"),
        (sdk.MotionOutcome.StoppedOnObject, "stopped before"),
        (sdk.MotionOutcome.TimedOut, "after 10 s"),
    ],
)
def test_each_outcome_carries_its_own_detail(backend, calls, outcome, fragment):
    calls.outcome = outcome

    assert fragment in backend.move_to(40.0, 0.2, 150.0, 10.0).detail


def test_a_recovery_that_completed_says_so_and_nothing_else(backend):
    detail = backend.recover().detail

    assert "completed" in detail
    assert "did not complete" not in detail


def test_a_healthy_gripper_says_all_is_well(backend):
    assert "reachable, active and reports no fault" in backend.health().detail


def test_a_minor_fault_is_reported_without_asking_for_a_recovery(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(gripper_fault=sdk.GripperFault.OverTemperature))

    detail = backend.health().detail

    assert "gripper fault OverTemperature" in detail
    assert "gripper_recover" not in detail
    assert "ask for a recovery" not in detail


def test_the_refusal_for_a_latched_fault_names_the_fault(backend, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
    )

    assert "InternalFault" in backend.move_to(40.0, 0.2, 150.0, 10.0).detail


def detail_seen(surface, backend, calls, monkeypatch, health):
    if surface == "fault_after_a_motion":
        monkeypatch.setattr(sdk, "get_health", lambda gripper: health if calls.moves else health_of())
    else:
        monkeypatch.setattr(sdk, "get_health", lambda gripper: health)
    if surface == "health":
        return backend.health().detail
    return backend.move_to(0.0, 0.2, 150.0, 10.0).detail


SURFACES = ["refused_motion", "health", "fault_after_a_motion"]
GRIPPER_REFUSAL = "Do not start a recovery yourself."
CONTROLLER_REFUSAL = "Do not start it yourself."
ACTIVATION_REFUSAL = "Do not start it yourself."
UNASKED_ADVICE = "tell the user, then call gripper_recover once"
ELIGIBLE_FAULTS = [sdk.GripperFault.BrakeProblem, sdk.GripperFault.UnderVoltage]
ASK_FIRST_FAULTS = [
    fault for fault in sdk.GripperFault if fault != sdk.GripperFault.None_ and fault not in ELIGIBLE_FAULTS
]


@pytest.mark.parametrize("surface", SURFACES)
def test_a_controller_fault_says_to_remove_the_cause_and_read_the_health_again_before_any_recovery(
    backend, calls, monkeypatch, surface
):
    health = health_of(has_major_fault=True, controller_fault=sdk.ControllerFault.EmergencyStop)

    detail = detail_seen(surface, backend, calls, monkeypatch, health)

    assert "may clear by itself" in detail
    assert "gripper_get_health again" in detail
    assert "ask for a recovery" in detail
    assert CONTROLLER_REFUSAL in detail


@pytest.mark.parametrize("surface", SURFACES)
def test_a_controller_fault_beside_a_gripper_fault_says_it_too(backend, calls, monkeypatch, surface):
    health = health_of(
        needs_recover=True,
        gripper_fault=sdk.GripperFault.InternalFault,
        controller_fault=sdk.ControllerFault.EmergencyStop,
    )

    assert "may clear by itself" in detail_seen(surface, backend, calls, monkeypatch, health)


@pytest.mark.parametrize("surface", SURFACES)
def test_a_gripper_fault_does_not_say_that_it_may_clear_by_itself(backend, calls, monkeypatch, surface):
    health = health_of(needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault)

    detail = detail_seen(surface, backend, calls, monkeypatch, health)

    assert "may clear by itself" not in detail
    assert "ask for a recovery" in detail


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize(
    ("health", "refusal"),
    [
        (health_of(needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault), GRIPPER_REFUSAL),
        (
            health_of(has_major_fault=True, controller_fault=sdk.ControllerFault.EmergencyStop),
            CONTROLLER_REFUSAL,
        ),
    ],
    ids=["gripper-fault", "controller-fault"],
)
def test_a_latched_fault_leaves_the_recovery_to_the_user_instead_of_pointing_at_the_tool(
    backend, calls, monkeypatch, surface, health, refusal
):
    detail = detail_seen(surface, backend, calls, monkeypatch, health)

    assert refusal in detail
    assert "gripper_recover" not in detail


@pytest.mark.parametrize("surface", ["refused_motion", "health"])
def test_a_gripper_that_is_not_active_leaves_the_activation_to_the_user_instead_of_pointing_at_the_tool(
    backend, calls, monkeypatch, surface
):
    detail = detail_seen(surface, backend, calls, monkeypatch, health_of(active=False))

    assert ACTIVATION_REFUSAL in detail
    assert "ask for the activation" in detail
    assert "gripper_activate" not in detail


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize(
    "health",
    [
        health_of(needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
        health_of(has_major_fault=True, controller_fault=sdk.ControllerFault.EmergencyStop),
        health_of(active=False),
    ],
    ids=["gripper-fault", "controller-fault", "not-active"],
)
def test_no_detail_asks_for_an_agreement(backend, calls, monkeypatch, surface, health):
    assert "agree" not in detail_seen(surface, backend, calls, monkeypatch, health)


@pytest.fixture
def unasked_backend(calls):
    return backend_with(recover_unasked=True)


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("fault", ELIGIBLE_FAULTS)
def test_a_server_that_recovers_unasked_tells_claude_to_call_the_recovery_for_a_fault_it_covers(
    unasked_backend, calls, monkeypatch, surface, fault
):
    health = health_of(needs_recover=True, gripper_fault=fault)

    detail = detail_seen(surface, unasked_backend, calls, monkeypatch, health)

    assert UNASKED_ADVICE in detail
    assert "without being asked" in detail
    assert "or to power-cycle the gripper" in detail
    assert "Do not start" not in detail
    assert "ask for a recovery" not in detail
    assert "may clear by itself" not in detail


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("fault", ASK_FIRST_FAULTS)
def test_a_server_that_recovers_unasked_still_leaves_the_recovery_to_the_user_for_a_fault_it_does_not_cover(
    unasked_backend, calls, monkeypatch, surface, fault
):
    health = health_of(needs_recover=True, gripper_fault=fault)

    detail = detail_seen(surface, unasked_backend, calls, monkeypatch, health)

    assert GRIPPER_REFUSAL in detail
    assert "ask for a recovery" in detail
    assert "gripper_recover" not in detail
    assert "without being asked" not in detail


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("gripper_fault", [sdk.GripperFault.None_, *ELIGIBLE_FAULTS])
def test_a_server_that_recovers_unasked_still_leaves_the_recovery_of_a_controller_fault_to_the_user(
    unasked_backend, calls, monkeypatch, surface, gripper_fault
):
    health = health_of(
        has_major_fault=True, gripper_fault=gripper_fault, controller_fault=sdk.ControllerFault.EmergencyStop
    )

    detail = detail_seen(surface, unasked_backend, calls, monkeypatch, health)

    assert "may clear by itself" in detail
    assert "gripper_get_health again" in detail
    assert CONTROLLER_REFUSAL in detail
    assert "ask for a recovery" in detail
    assert "gripper_recover" not in detail
    assert "without being asked" not in detail


def test_a_server_that_recovers_unasked_still_leaves_the_activation_to_the_user(unasked_backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(active=False))

    for detail in (unasked_backend.health().detail, unasked_backend.move_to(40.0, 0.2, 150.0, 10.0).detail):
        assert ACTIVATION_REFUSAL in detail
        assert "gripper_activate" not in detail


@pytest.mark.parametrize("result", [sdk.ActivationResult.Activated, sdk.ActivationResult.Timeout])
def test_a_server_that_recovers_unasked_advises_one_recovery_and_then_the_ask_first_wording_until_a_motion_works(
    unasked_backend, calls, monkeypatch, result
):
    calls.recovery = result
    fault = health_of(needs_recover=True, gripper_fault=sdk.GripperFault.UnderVoltage)
    monkeypatch.setattr(sdk, "get_health", lambda gripper: fault)

    assert UNASKED_ADVICE in unasked_backend.health().detail
    unasked_backend.recover()
    after_the_recovery = [unasked_backend.health().detail, unasked_backend.move_to(0.0, 0.2, 150.0, 10.0).detail]

    for detail in after_the_recovery:
        assert GRIPPER_REFUSAL in detail
        assert "without being asked" not in detail
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of())
    assert unasked_backend.move_to(0.0, 0.2, 150.0, 10.0).outcome == "reached"
    monkeypatch.setattr(sdk, "get_health", lambda gripper: fault)
    assert UNASKED_ADVICE in unasked_backend.health().detail


def test_a_fault_that_returns_after_a_successful_recovery_and_a_motion_gets_the_ask_first_wording(
    unasked_backend, calls, monkeypatch
):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of())
    assert unasked_backend.recover().outcome == "recovered"
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(needs_recover=bool(calls.moves), gripper_fault=sdk.GripperFault.UnderVoltage),
    )

    motion = unasked_backend.move_to(0.0, 0.2, 150.0, 10.0)

    assert motion.outcome == "incomplete"
    assert GRIPPER_REFUSAL in motion.detail
    assert "without being asked" not in motion.detail


def test_the_ask_first_wording_after_a_recovery_belongs_to_the_backend_that_recovered(calls, monkeypatch):
    first, second = backend_with(recover_unasked=True), backend_with(recover_unasked=True)
    fault = health_of(needs_recover=True, gripper_fault=sdk.GripperFault.UnderVoltage)
    monkeypatch.setattr(sdk, "get_health", lambda gripper: fault)

    first.recover()

    assert GRIPPER_REFUSAL in first.health().detail
    assert UNASKED_ADVICE in second.health().detail


@pytest.mark.parametrize("surface", ["refused_motion", "health"])
def test_a_simulated_gripper_that_is_not_active_tells_claude_to_activate_it(calls, monkeypatch, surface):
    detail = detail_seen(surface, backend_with(name="simulated"), calls, monkeypatch, health_of(active=False))

    assert "call gripper_activate" in detail
    assert "Do not start" not in detail
    assert "ask for the activation" not in detail


def test_the_real_recovery_of_the_sdk_completes_on_the_simulated_gripper():
    backend = SdkBackend("2f_85", PROFILE, sdk.make_fake_gripper)

    assert backend.recover().outcome == "recovered"


def fault_latching_after_the_motion(monkeypatch, calls, **fault):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(needs_recover=bool(calls.moves), **fault))


@pytest.mark.parametrize("outcome", [sdk.MotionOutcome.Reached, sdk.MotionOutcome.StoppedOnObject])
def test_a_motion_that_ends_with_a_major_fault_latched_is_incomplete_and_names_the_fault(
    backend, calls, monkeypatch, outcome
):
    fault_latching_after_the_motion(monkeypatch, calls, gripper_fault=sdk.GripperFault.Overcurrent)
    calls.outcome = outcome

    motion = backend.move_to(0.0, 0.2, 150.0, 10.0)

    assert motion.outcome == "incomplete"
    assert "Overcurrent" in motion.detail
    assert "may not have moved as commanded" in motion.detail


def test_a_timed_out_motion_with_a_fault_latched_keeps_its_stays_in_force_warning(backend, calls, monkeypatch):
    fault_latching_after_the_motion(monkeypatch, calls, gripper_fault=sdk.GripperFault.Overcurrent)
    calls.outcome = sdk.MotionOutcome.TimedOut

    motion = backend.move_to(0.0, 0.2, 150.0, 10.0)

    assert (motion.outcome, "Overcurrent" in motion.detail) == ("incomplete", True)
    assert "stays in force" in motion.detail


@pytest.mark.parametrize(
    "minor", [sdk.GripperFault.NoCommunication, sdk.GripperFault.OverTemperature, sdk.GripperFault.ActionDelayed]
)
def test_a_minor_fault_after_a_motion_does_not_downgrade_it(backend, calls, monkeypatch, minor):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(gripper_fault=minor))

    assert backend.move_to(0.0, 0.2, 150.0, 10.0).outcome == "reached"


def test_a_gripper_that_is_not_active_says_its_calibration_may_be_running(backend, monkeypatch):
    monkeypatch.setattr(sdk, "get_health", lambda gripper: health_of(active=False))

    detail = backend.health().detail

    assert "still running" in detail
    assert "ask for the activation" in detail
    assert ACTIVATION_REFUSAL in detail


def test_a_stale_latched_fault_on_a_link_that_is_down_does_not_invite_a_recovery(backend, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(reachable=False, needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
    )

    health = backend.health()

    assert (health.reachable, health.fault_needs_recover) == (False, True)
    assert "ask for a recovery" not in health.detail
    assert "Do not start" not in health.detail
    assert "refused until the link is back" in health.detail


def test_a_recovery_whose_link_drops_before_the_fault_can_be_read_is_incomplete(backend, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(reachable=False, needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
    )

    recovery = backend.recover()

    assert recovery.outcome == "incomplete"
    assert "link" in recovery.detail
    assert "Do not call gripper_recover again" not in recovery.detail


def test_a_latched_fault_read_while_the_link_is_down_does_not_downgrade_a_motion(backend, calls, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(
            reachable=not calls.moves,
            needs_recover=bool(calls.moves),
            gripper_fault=sdk.GripperFault.Overcurrent,
        ),
    )

    assert backend.move_to(0.0, 0.2, 150.0, 10.0).outcome == "reached"


@pytest.mark.parametrize("outcome", [sdk.MotionOutcome.NotSent])
def test_a_motion_that_sent_nothing_takes_its_outcome_and_detail_from_the_tables(backend, calls, monkeypatch, outcome):
    calls.outcome = outcome
    monkeypatch.setitem(sdk_backend.OUTCOMES, outcome, "incomplete")
    monkeypatch.setitem(sdk_backend.DETAILS, outcome, "From the table.")

    motion = backend.move_to(40.0, 0.2, 150.0, 10.0)

    assert (motion.outcome, motion.detail) == ("incomplete", "From the table.")


def test_a_motion_refused_on_a_link_that_is_down_does_not_invite_a_recovery_and_says_an_earlier_request_may_stay(
    backend, monkeypatch
):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(reachable=False, needs_recover=True, gripper_fault=sdk.GripperFault.InternalFault),
    )

    motion = backend.move_to(40.0, 0.2, 150.0, 10.0)

    assert motion.outcome == "refused"
    assert "not reachable" in motion.detail
    assert "gripper_recover" not in motion.detail
    assert "ask for a recovery" not in motion.detail
    assert "still in force" in motion.detail


def test_a_motion_during_which_a_controller_fault_latches_is_incomplete(backend, calls, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: (
            health_of(has_major_fault=True, controller_fault=sdk.ControllerFault.EmergencyStop)
            if calls.moves
            else health_of()
        ),
    )

    motion = backend.move_to(0.0, 0.2, 150.0, 10.0)

    assert motion.outcome == "incomplete"
    assert "EmergencyStop" in motion.detail


@pytest.mark.parametrize("outcome", [sdk.MotionOutcome.Reached, sdk.MotionOutcome.StoppedOnObject])
def test_a_fault_during_a_motion_does_not_also_claim_the_motion_reached(backend, calls, monkeypatch, outcome):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(needs_recover=bool(calls.moves), gripper_fault=sdk.GripperFault.Overcurrent),
    )
    calls.outcome = outcome

    motion = backend.move_to(0.0, 0.2, 150.0, 10.0)

    assert "reached the commanded" not in motion.detail
    assert "stopped before" not in motion.detail


def test_a_timed_out_motion_still_reports_where_the_fingers_are(backend, calls, monkeypatch):
    calls.outcome = sdk.MotionOutcome.TimedOut
    monkeypatch.setattr(sdk, "get_state", lambda gripper, profile: state_of(opening_metres=0.0387))

    assert backend.move_to(40.0, 0.2, 150.0, 10.0).final_opening_mm == pytest.approx(38.7)


def test_a_motion_that_ends_in_a_fault_still_reports_where_the_fingers_are(backend, calls, monkeypatch):
    monkeypatch.setattr(
        sdk,
        "get_health",
        lambda gripper: health_of(needs_recover=bool(calls.moves), gripper_fault=sdk.GripperFault.Overcurrent),
    )

    assert backend.move_to(0.0, 0.2, 150.0, 10.0).final_opening_mm == pytest.approx(40.0)


def test_a_motion_that_stopped_on_an_object_says_how_to_raise_and_how_to_lower_the_grip(backend, calls):
    calls.outcome = sdk.MotionOutcome.StoppedOnObject

    detail = backend.move_to(40.0, 0.2, 150.0, 10.0).detail

    assert "opening you last requested changes nothing" in detail
    assert "To raise the grip" not in detail and "to raise the grip" in detail
    assert "to lower it, open fully with a high effort" in detail


def test_a_motion_that_timed_out_says_it_stays_in_force_and_there_is_no_stop_command(backend, calls):
    calls.outcome = sdk.MotionOutcome.TimedOut

    detail = backend.move_to(40.0, 0.2, 150.0, 10.0).detail

    assert "stays in force" in detail
    assert "no stop command" in detail
