import threading
import time
from datetime import UTC, datetime

import pytest
from fakes.gripper import MockGripperBackend
from fastmcp.exceptions import ToolError

from robotiq_mcp import discovery
from robotiq_mcp.backend import BackendHealth, BackendMotion, BackendState
from robotiq_mcp.config import GRIPPER_NAME
from robotiq_mcp.errors import UnknownGripperError
from robotiq_mcp.service import GripperService


def test_the_listing_gives_the_name_model_and_ranges_of_the_backend(service):
    (info,) = service.list_grippers()

    assert (info.gripper_name, info.model, info.backend) == (GRIPPER_NAME, "mock_2f_85", "mock")
    assert (info.max_opening_mm, info.min_speed_mm_s, info.max_speed_mm_s) == (85.0, 20.0, 150.0)


def test_the_backends_are_found_at_the_first_call_and_not_before():
    searches = []

    def provider():
        searches.append(1)
        return {GRIPPER_NAME: MockGripperBackend()}

    service = GripperService(provider)
    assert searches == []

    service.list_grippers()
    service.list_grippers()

    assert searches == [1]


def test_a_search_that_failed_is_made_again_at_the_next_call():
    searches = []

    def provider():
        searches.append(1)
        if len(searches) == 1:
            raise RuntimeError("no port")
        return {GRIPPER_NAME: MockGripperBackend()}

    service = GripperService(provider)
    with pytest.raises(RuntimeError, match="no port"):
        service.list_grippers()

    assert [info.gripper_name for info in service.list_grippers()] == [GRIPPER_NAME]


def test_an_unknown_gripper_name_lists_the_known_ones(service):
    with pytest.raises(UnknownGripperError, match=f"Unknown gripper 'left'. Available: {GRIPPER_NAME}"):
        service.get_state("left")


def test_the_state_carries_the_reading_rounded_and_stamped(service, gripper):
    gripper.opening_mm = 41.23456

    state = service.get_state(GRIPPER_NAME)

    assert (state.opening_mm, state.object_detected, state.backend) == (41.23, False, "mock")
    assert abs((datetime.now(UTC) - state.measured_at).total_seconds()) < 5


def test_a_reading_the_backend_could_not_take_stays_empty_with_its_reason(service, gripper):
    gripper.read_state = lambda: BackendState(None, None, "The link is down.")

    state = service.get_state(GRIPPER_NAME)

    assert (state.opening_mm, state.object_detected, state.detail) == (None, None, "The link is down.")


def test_the_health_carries_what_the_backend_reports(service, gripper):
    gripper.current_health = BackendHealth(True, False, "gripper fault OverTemperature", False, "Cooling down.")

    health = service.get_health(GRIPPER_NAME)

    assert (health.reachable, health.active, health.fault, health.fault_needs_recover, health.detail) == (
        True,
        False,
        "gripper fault OverTemperature",
        False,
        "Cooling down.",
    )


def test_the_first_calls_arriving_together_search_for_the_backends_once():
    searches = []

    def provider():
        searches.append(1)
        time.sleep(0.05)
        return {GRIPPER_NAME: MockGripperBackend()}

    service = GripperService(provider)
    askers = [threading.Thread(target=service.list_grippers) for _ in range(4)]

    for asker in askers:
        asker.start()
    for asker in askers:
        asker.join()

    assert searches == [1]


def test_a_second_discoverer_gets_a_numbered_name(monkeypatch):
    monkeypatch.setattr(discovery, "DISCOVERERS", [lambda environment: "first", lambda environment: "second"])

    assert discovery.discover_grippers({}) == {GRIPPER_NAME: "first", f"{GRIPPER_NAME}_2": "second"}


@pytest.mark.parametrize("value", [38.7000001, 38.7000009])
def test_the_millimetres_of_a_result_are_rounded(service, gripper, value):
    gripper.next_motion = BackendMotion("reached", value)

    assert service.open_fully(GRIPPER_NAME).achieved_opening_mm == 38.7


@pytest.mark.parametrize(
    "command",
    [
        lambda service, name: service.get_state(name),
        lambda service, name: service.get_health(name),
        lambda service, name: service.open_fully(name),
        lambda service, name: service.close_fully(name),
        lambda service, name: service.move_to_opening(name, 40.0),
        lambda service, name: service.recover(name),
    ],
    ids=["state", "health", "open", "close", "move_to", "recover"],
)
def test_every_command_of_the_service_refuses_an_unknown_name(service, gripper, command):
    with pytest.raises(UnknownGripperError, match="Unknown gripper 'left'"):
        command(service, "left")

    assert gripper.calls == []


def test_a_gripper_that_is_not_reachable_is_reported_as_such(service, gripper):
    gripper.current_health = BackendHealth(False, True, None, False, "Link down.")

    assert service.get_health(GRIPPER_NAME).reachable is False


def test_an_unknown_gripper_error_is_a_tool_error_so_that_its_text_is_never_masked():
    assert issubclass(UnknownGripperError, ToolError)
