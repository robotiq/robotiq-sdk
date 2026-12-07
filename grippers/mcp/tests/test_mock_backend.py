from fakes.gripper import MockGripperBackend, instant

from robotiq_mcp.backend import GripperBackend


def test_the_mock_provides_what_a_backend_has_to():
    assert isinstance(MockGripperBackend(), GripperBackend)


def test_a_move_in_free_space_reaches_the_opening():
    gripper = MockGripperBackend(sleep_fn=instant)

    motion = gripper.move_to(30.0, effort=0.2, speed_mm_s=150.0, timeout_s=10.0)

    assert (motion.outcome, motion.final_opening_mm) == ("reached", 30.0)
    assert gripper.read_state().opening_mm == 30.0


def test_closing_on_an_object_stops_at_its_width():
    gripper = MockGripperBackend(object_width_mm=40.0, sleep_fn=instant)

    motion = gripper.move_to(0.0, effort=0.2, speed_mm_s=150.0, timeout_s=10.0)

    assert (motion.outcome, motion.final_opening_mm) == ("stopped_on_object", 40.0)


def test_a_move_longer_than_its_timeout_is_incomplete_and_leaves_the_fingers_put():
    gripper = MockGripperBackend(sleep_fn=instant)

    motion = gripper.move_to(0.0, effort=0.2, speed_mm_s=20.0, timeout_s=1.0)

    assert (motion.outcome, motion.final_opening_mm) == ("incomplete", 85.0)


def test_every_call_is_recorded_with_what_the_service_sent():
    gripper = MockGripperBackend(sleep_fn=instant)

    gripper.move_to(10.0, effort=0.5, speed_mm_s=80.0, timeout_s=7.0)

    (call,) = gripper.calls
    assert (call.opening_mm, call.effort, call.speed_mm_s, call.timeout_s) == (10.0, 0.5, 80.0, 7.0)
