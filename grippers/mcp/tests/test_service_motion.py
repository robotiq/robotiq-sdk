import math

import pytest

from robotiq_mcp.backend import BackendMotion
from robotiq_mcp.defaults import DEFAULT_EFFORT, GRIPPER_NAME, MOTION_TIMEOUT_S


def test_open_goes_to_the_widest_opening_and_close_to_the_narrowest(service, gripper):
    service.close_fully(GRIPPER_NAME)
    service.open_fully(GRIPPER_NAME)

    assert [call.opening_mm for call in gripper.calls] == [0.0, 85.0]


def test_a_move_sends_the_opening_in_millimetres_with_the_default_effort_and_timeout(service, gripper):
    result = service.move_to_opening(GRIPPER_NAME, 40.0)

    (call,) = gripper.calls
    assert (call.opening_mm, call.effort, call.timeout_s) == (40.0, DEFAULT_EFFORT, MOTION_TIMEOUT_S)
    assert (result.commanded_opening_mm, result.achieved_opening_mm, result.outcome) == (40.0, 40.0, "reached")


def test_the_default_effort_is_0_2_and_the_timeout_ten_seconds(service, gripper):
    service.move_to_opening(GRIPPER_NAME, 40.0)

    assert (gripper.calls[0].effort, gripper.calls[0].timeout_s) == (0.2, 10.0)


def test_a_request_far_outside_the_range_does_not_print_a_huge_number(service):
    result = service.move_to_opening(GRIPPER_NAME, 1e308)

    assert "Requested 1e+308 mm, clamped to 85 mm." in result.detail


def test_a_move_without_a_speed_runs_at_the_fastest_the_backend_allows(service, gripper):
    service.move_to_opening(GRIPPER_NAME, 40.0)

    assert gripper.calls[0].speed_mm_s == 150.0


@pytest.mark.parametrize(("requested", "sent"), [(500.0, 85.0), (-5.0, 0.0)])
def test_an_opening_outside_the_range_is_clamped_and_said_so(service, gripper, requested, sent):
    result = service.move_to_opening(GRIPPER_NAME, requested)

    assert gripper.calls[0].opening_mm == sent
    assert result.commanded_opening_mm == sent
    assert f"Requested {requested:g} mm, clamped to {sent:g} mm." in result.detail


@pytest.mark.parametrize(("requested", "sent"), [(3.0, 1.0), (-1.0, 0.0), (0.5, 0.5)])
def test_an_effort_outside_zero_to_one_is_clamped(service, gripper, requested, sent):
    result = service.move_to_opening(GRIPPER_NAME, 40.0, effort=requested)

    assert gripper.calls[0].effort == sent
    assert ("clamped" in result.detail) == (requested != sent)


@pytest.mark.parametrize(("requested", "sent"), [(500.0, 150.0), (1.0, 20.0), (60.0, 60.0)])
def test_a_speed_outside_the_range_of_the_gripper_is_clamped(service, gripper, requested, sent):
    result = service.move_to_opening(GRIPPER_NAME, 40.0, speed_mm_s=requested)

    assert gripper.calls[0].speed_mm_s == sent
    assert ("clamped" in result.detail) == (requested != sent)


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("argument", ["opening_mm", "effort", "speed_mm_s"])
def test_a_number_that_is_not_finite_is_refused_before_the_backend_sees_it(service, gripper, argument, bad):
    arguments = {"opening_mm": 40.0, "effort": None, "speed_mm_s": None} | {argument: bad}

    with pytest.raises(ValueError, match=argument):
        service.move_to_opening(GRIPPER_NAME, **arguments)

    assert gripper.calls == []


def test_a_motion_that_met_something_reports_an_object(service, gripper):
    gripper.next_motion = BackendMotion("stopped_on_object", 38.5, "Stopped on something.")

    result = service.close_fully(GRIPPER_NAME)

    assert (result.outcome, result.object_detected, result.achieved_opening_mm) == ("stopped_on_object", True, 38.5)
    assert result.detail == "Stopped on something."


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [("stopped_on_object", True), ("reached", False), ("incomplete", None), ("refused", None)],
)
def test_the_object_flag_is_known_only_when_the_motion_ended(service, gripper, outcome, expected):
    gripper.next_motion = BackendMotion(outcome, None)

    assert service.close_fully(GRIPPER_NAME).object_detected is expected


def test_a_refused_motion_has_no_achieved_opening(service, gripper):
    gripper.next_motion = BackendMotion("refused", None, "Nothing was sent.")

    result = service.open_fully(GRIPPER_NAME)

    assert (result.outcome, result.achieved_opening_mm) == ("refused", None)


def test_the_clamp_notes_and_the_backend_detail_join_into_one_text(service, gripper):
    gripper.next_motion = BackendMotion("reached", 85.0, "Done.")

    result = service.move_to_opening(GRIPPER_NAME, 500.0, effort=3.0, speed_mm_s=1.0)

    assert result.commanded_opening_mm == 85.0
    assert result.detail == (
        "Requested 500 mm, clamped to 85 mm. Requested effort 3, clamped to 1. "
        "Requested speed 1 mm/s, clamped to 20 mm/s. Done."
    )


def test_an_effort_of_zero_is_sent_as_zero_and_not_replaced_by_the_default(service, gripper):
    result = service.move_to_opening(GRIPPER_NAME, 40.0, effort=0.0)

    assert gripper.calls[0].effort == 0.0
    assert "effort" not in result.detail


def test_a_speed_of_zero_is_raised_to_the_slowest_speed_and_said_so(service, gripper):
    result = service.move_to_opening(GRIPPER_NAME, 40.0, speed_mm_s=0.0)

    assert gripper.calls[0].speed_mm_s == 20.0
    assert "Requested speed 0 mm/s, clamped to 20 mm/s." in result.detail


def test_a_request_that_differs_from_its_limit_by_less_than_the_display_gets_no_clamp_note(service):
    result = service.move_to_opening(GRIPPER_NAME, 85.0000001, effort=1.0000001, speed_mm_s=150.0000001)

    assert result.detail == ""


def test_a_small_clamp_is_still_said(service):
    result = service.move_to_opening(GRIPPER_NAME, 40.0, effort=1.04)

    assert "clamped to 1" in result.detail
