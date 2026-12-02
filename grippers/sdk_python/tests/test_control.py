import datetime
import math
import pathlib
import re
import time

import pytest

import robotiq_grippers as rg

MOTIONS = {
    "move_to": lambda gripper, profile, *args, **options: rg.move_to(gripper, 0.04, profile, *args, **options),
    "open": lambda gripper, profile, *args, **options: rg.open(gripper, profile, *args, **options),
    "close": lambda gripper, profile, *args, **options: rg.close(gripper, profile, *args, **options),
}


@pytest.fixture(params=MOTIONS.values(), ids=MOTIONS.keys())
def motion(request):
    return request.param


@pytest.fixture
def options(profile):
    return {"speed": profile.max_speed, "effort": 0.5}


def test_a_motion_reports_how_it_ended(gripper, profile, options, motion):
    assert motion(gripper, profile, **options).outcome == rg.MotionOutcome.Reached


def test_open_and_close_move_to_the_ends_of_the_profile(gripper, profile, options):
    assert rg.close(gripper, profile, **options).outcome == rg.MotionOutcome.Reached
    assert rg.get_state(gripper, profile).opening_metres == pytest.approx(profile.min_opening, abs=0.003)
    assert rg.open(gripper, profile, **options).outcome == rg.MotionOutcome.Reached
    assert rg.get_state(gripper, profile).opening_metres == pytest.approx(profile.max_opening, abs=0.003)


@pytest.mark.parametrize("function", [rg.move_to, rg.open, rg.close], ids=["move_to", "open", "close"])
def test_speed_comes_before_effort_and_timeout(function):
    assert "*, speed: float, effort: float, timeout: datetime.timedelta" in function.__nb_signature__[0][0]


DEFAULT_TIMEOUT_SECONDS = {
    "move_to": (rg.move_to, 10),
    "open": (rg.open, 10),
    "close": (rg.close, 10),
    "activate": (rg.activate, 15),
    "recover_from_fault": (rg.recover_from_fault, 15),
}


@pytest.mark.parametrize(
    ("function", "seconds"), DEFAULT_TIMEOUT_SECONDS.values(), ids=DEFAULT_TIMEOUT_SECONDS.keys()
)
def test_the_default_timeout_is_the_sdks_own(function, seconds):
    assert function.__nb_signature__[0][2] == (datetime.timedelta(seconds=seconds),)


CONTROL_HEADER = ("Robotiq", "detail", "control.hpp")


def declared_parameters(name):
    here = pathlib.Path(__file__).resolve()
    for root in (here.parents[2] / "sdk_cpp", here.parents[1] / "grippers" / "sdk_cpp"):
        header = root.joinpath("include", *CONTROL_HEADER)
        if header.is_file():
            declaration = re.search(rf"MotionResult\s+{name}\(([^)]*)\)", header.read_text(encoding="utf-8"))
            assert declaration, f"no declaration of {name} in {header}"
            return [parameter.split("=")[0].split()[-1] for parameter in declaration.group(1).split(",")]
    pytest.skip("the SDK headers are not next to the tests")


@pytest.mark.parametrize("name", ["moveTo", "open", "close"])
def test_the_cpp_declaration_orders_speed_before_effort_and_timeout(name):
    parameters = [parameter.lower() for parameter in declared_parameters(name)]
    speed = next(i for i, parameter in enumerate(parameters) if "speed" in parameter)
    effort = next(i for i, parameter in enumerate(parameters) if "effort" in parameter)
    timeout = next(i for i, parameter in enumerate(parameters) if "timeout" in parameter)
    assert speed < effort < timeout, f"the bindings pass speed, effort and timeout in this order: {parameters}"


def test_speed_and_effort_are_required_keywords(gripper, profile, motion):
    with pytest.raises(TypeError):
        motion(gripper, profile, 0.1, 0.5)
    with pytest.raises(TypeError):
        motion(gripper, profile, effort=0.5)
    with pytest.raises(TypeError):
        motion(gripper, profile, speed=profile.max_speed)


@pytest.mark.parametrize(
    "bad",
    [{"speed": -1.0}, {"effort": -0.1}, {"speed": math.nan}, {"effort": math.nan}, {"speed": math.inf}, {"effort": math.inf}],
    ids=["speed-negative", "effort-negative", "speed-nan", "effort-nan", "speed-inf", "effort-inf"],
)
def test_a_quantity_with_no_register_value_sends_nothing(gripper, profile, options, motion, bad):
    assert motion(gripper, profile, **{**options, **bad}).outcome == rg.MotionOutcome.NotSent


@pytest.mark.parametrize("opening", [math.nan, math.inf, -math.inf])
def test_an_opening_with_no_register_value_sends_nothing(gripper, profile, options, opening):
    assert rg.move_to(gripper, opening, profile, **options).outcome == rg.MotionOutcome.NotSent


def test_an_opening_outside_the_range_is_clamped_and_reports_reached(gripper, profile, options):
    assert rg.move_to(gripper, 10.0, profile, **options).outcome == rg.MotionOutcome.Reached
    assert rg.get_state(gripper, profile).opening_metres == pytest.approx(profile.max_opening, abs=0.003)


def test_a_motion_on_an_inactive_gripper_is_not_ready(idle_gripper, profile, options, motion):
    result = motion(idle_gripper, profile, timeout=datetime.timedelta(seconds=5), **options)
    assert result.outcome == rg.MotionOutcome.NotReady
    assert not rg.get_health(idle_gripper).active


SLOW_LINK_HZ = 2.0
ACTIVATION_TIMEOUT_S = 30
MIN_BLOCKED_S = 0.5
MIN_OTHER_THREAD_TICKS = 3


def test_a_motion_releases_the_gil_while_it_blocks(profile, options, motion, ticks_during):
    config = rg.ConnectionConfig()
    config.connection_frequency = SLOW_LINK_HZ
    slow_gripper = rg.make_fake_gripper(config)
    rg.activate(slow_gripper, datetime.timedelta(seconds=ACTIVATION_TIMEOUT_S))
    result = []
    ticks, elapsed = ticks_during(lambda: result.append(motion(slow_gripper, profile, **options)))
    assert result[0].outcome == rg.MotionOutcome.Reached
    assert elapsed > MIN_BLOCKED_S
    assert ticks >= MIN_OTHER_THREAD_TICKS, "another thread starved while the motion blocked"


@pytest.mark.parametrize("timeout", [datetime.timedelta(0), datetime.timedelta(seconds=-1)], ids=["zero", "negative"])
def test_a_timeout_of_zero_or_less_still_sends_the_request(gripper, profile, options, timeout):
    result = rg.close(gripper, profile, timeout=timeout, **options)
    assert result.outcome == rg.MotionOutcome.TimedOut
    deadline = time.monotonic() + 5.0
    while rg.get_state(gripper, profile).opening_metres > profile.min_opening + 0.003 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert rg.get_state(gripper, profile).opening_metres == pytest.approx(profile.min_opening, abs=0.003)


HANDSHAKES = {
    "activate": lambda gripper, timeout: rg.activate(gripper, timeout),
    "recover_from_fault": lambda gripper, timeout: rg.recover_from_fault(gripper, timeout),
}


@pytest.mark.parametrize("handshake", HANDSHAKES.values(), ids=HANDSHAKES.keys())
def test_a_blocking_handshake_releases_the_gil(handshake, ticks_during):
    config = rg.ConnectionConfig()
    config.connection_frequency = SLOW_LINK_HZ
    gripper = rg.make_fake_gripper(config)
    ticks, elapsed = ticks_during(lambda: handshake(gripper, datetime.timedelta(seconds=ACTIVATION_TIMEOUT_S)))
    assert elapsed > MIN_BLOCKED_S
    assert ticks >= MIN_OTHER_THREAD_TICKS, "another thread starved while the handshake blocked"


def test_results_are_read_only(gripper, profile, options):
    result = rg.close(gripper, profile, **options)
    with pytest.raises(AttributeError):
        result.outcome = rg.MotionOutcome.Reached
    with pytest.raises(AttributeError):
        rg.get_health(gripper).reachable = False


def test_get_state_reads_opening_and_object_detection(gripper, profile, options):
    rg.move_to(gripper, 0.04, profile, **options)
    state = rg.get_state(gripper, profile)
    assert state.opening_metres == pytest.approx(0.04, abs=0.003)
    assert state.object_detection == rg.ObjectDetection.AtRequestedPosition


def test_get_health_of_a_healthy_gripper(gripper):
    health = rg.get_health(gripper)
    assert health.reachable
    assert health.active
    assert not health.needs_recover
    assert health.fault.gripper_fault() == rg.GripperFault.None_
    assert health.fault.controller_fault() == rg.ControllerFault.None_
    assert health.fault.raw() == 0


def test_get_health_of_an_inactive_gripper(idle_gripper):
    health = rg.get_health(idle_gripper)
    assert health.reachable
    assert not health.active


def test_recover_from_fault_runs_the_handshake_with_a_default_and_a_given_timeout(gripper):
    assert rg.recover_from_fault(gripper) == rg.ActivationResult.Activated
    assert rg.recover_from_fault(gripper, datetime.timedelta(seconds=5)) == rg.ActivationResult.Activated


def test_the_final_status_exposes_its_fields(gripper, profile, options):
    status = rg.close(gripper, profile, **options).final_status
    flags = status.gripper_status
    assert flags.activated()
    assert flags.go_to_enabled()
    assert flags.activation_state() == rg.ActivationState.Complete
    assert flags.object_detection() == rg.ObjectDetection.AtRequestedPosition
    assert status.position == status.position_request_echo == profile.closed_position
    assert isinstance(flags.raw(), int)
    assert isinstance(status.current, int)
    assert status.fault_status.raw() == 0


def test_open_and_close_do_not_shadow_the_builtins_on_a_star_import():
    assert "open" not in rg.__all__
    assert "close" not in rg.__all__
    assert callable(rg.open) and callable(rg.close)
