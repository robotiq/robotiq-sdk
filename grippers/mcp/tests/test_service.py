import threading
from datetime import UTC, datetime

import pytest
from fakes.gripper import MockGripperBackend
from fakes.locks import HANG_CAP_S
from fastmcp.exceptions import ToolError

from robotiq_mcp import _core as sdk
from robotiq_mcp import discovery
from robotiq_mcp.backend import BackendHealth, BackendMotion, BackendState
from robotiq_mcp.defaults import GRIPPER_NAME, REAL_BACKEND, SIMULATED_BACKEND
from robotiq_mcp.errors import ConfigurationError, DiscoveryError, UnknownGripperError
from robotiq_mcp.models import GripperConfiguration
from robotiq_mcp.sdk_backend import SdkBackend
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


def test_the_first_calls_arriving_together_search_for_the_backends_once(lock_watch):
    searches, started, release = [], threading.Event(), threading.Event()

    def provider():
        searches.append(1)
        started.set()
        release.wait(HANG_CAP_S)
        return {GRIPPER_NAME: MockGripperBackend()}

    service = GripperService(provider)
    first = threading.Thread(target=service.list_grippers)
    first.start()
    assert started.wait(HANG_CAP_S)
    others = [threading.Thread(target=service.list_grippers) for _ in range(3)]
    for asker in others:
        asker.start()
    assert lock_watch.wait_until_blocked(3)
    release.set()
    for asker in (first, *others):
        asker.join(HANG_CAP_S)

    assert searches == [1]


def test_a_second_discoverer_gets_a_numbered_name(monkeypatch):
    first, second = MockGripperBackend(), MockGripperBackend()
    monkeypatch.setattr(discovery, "DISCOVERERS", [lambda environment: first, lambda environment: second])

    assert discovery.discover_grippers({}) == {GRIPPER_NAME: first, f"{GRIPPER_NAME}_2": second}


def test_a_simulated_backend_keeps_its_label_in_its_name_whatever_its_number(monkeypatch):
    first, second = MockGripperBackend(), MockGripperBackend()
    first.name = second.name = SIMULATED_BACKEND
    monkeypatch.setattr(discovery, "DISCOVERERS", [lambda environment: first, lambda environment: second])

    assert list(discovery.discover_grippers({})) == [
        f"{GRIPPER_NAME}_{SIMULATED_BACKEND}",
        f"{GRIPPER_NAME}_2_{SIMULATED_BACKEND}",
    ]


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


def configured_service(gripper=None, fail_with=None):
    searches, configured = [], []

    def provider():
        searches.append(1)
        return {GRIPPER_NAME: gripper or MockGripperBackend()}

    def configurator(model, port):
        if fail_with:
            raise fail_with
        configured.append((model, port))
        return GripperConfiguration(model=model, port=port, detail="", backend=REAL_BACKEND)

    return GripperService(provider, configurator), searches, configured


def test_a_configuration_is_applied_and_the_grippers_are_looked_for_again():
    service, searches, configured = configured_service()
    service.list_grippers()

    result = service.configure("2f_140", "/dev/ttyUSB1")
    service.list_grippers()

    assert configured == [("2f_140", "/dev/ttyUSB1")]
    assert (result.model, result.port) == ("2f_140", "/dev/ttyUSB1")
    assert len(searches) == 2


def test_a_configuration_is_refused_once_a_gripper_has_connected(gripper):
    service, searches, configured = configured_service(gripper)
    service.get_state(GRIPPER_NAME)

    with pytest.raises(ConfigurationError) as error:
        service.configure("2f_85", None)

    assert "restart" in str(error.value).lower()
    assert configured == []
    assert len(searches) == 1


def test_a_configuration_that_is_not_valid_changes_nothing_and_the_grippers_are_found_again():
    service, _, configured = configured_service(fail_with=DiscoveryError("Unknown gripper model"))
    service.list_grippers()

    with pytest.raises(DiscoveryError):
        service.configure("2f_90", None)

    assert [info.gripper_name for info in service.list_grippers()] == [GRIPPER_NAME]
    assert configured == []


def test_a_service_made_without_a_configurator_cannot_be_configured():
    with pytest.raises(ConfigurationError):
        GripperService(lambda: {}).configure("2f_85", None)


def test_a_configuration_is_refused_while_the_first_call_is_still_connecting():
    class Connecting(MockGripperBackend):
        def __init__(self):
            super().__init__()
            self.started, self.release = threading.Event(), threading.Event()

        def read_state(self):
            self.used = True
            self.started.set()
            self.release.wait(5)
            return super().read_state()

    gripper = Connecting()
    service, _, configured = configured_service(gripper)
    first_call = threading.Thread(target=service.get_state, args=(GRIPPER_NAME,))
    first_call.start()
    assert gripper.started.wait(5)

    with pytest.raises(ConfigurationError):
        service.configure("2f_140", "/dev/ttyUSB1")
    gripper.release.set()
    first_call.join(5)

    assert configured == []


def test_a_configuration_is_accepted_after_a_connection_attempt_that_failed():
    def refuse():
        raise DiscoveryError("The port is in use by another program.")

    searches, configured = [], []

    def provider():
        searches.append(1)
        return {GRIPPER_NAME: SdkBackend("2f_85", sdk.profile_named("2f_85"), refuse)}

    def configurator(model, port):
        configured.append((model, port))
        return GripperConfiguration(model=model, port=port, detail="", backend=REAL_BACKEND)

    service = GripperService(provider, configurator)
    with pytest.raises(DiscoveryError):
        service.get_state(GRIPPER_NAME)

    service.configure("2f_85", "/dev/ttyUSB1")

    assert configured == [("2f_85", "/dev/ttyUSB1")]


def test_a_call_that_was_handed_the_old_gripper_cannot_connect_it_after_a_configuration():
    backends, attempts = [], []

    def provider():
        backends.append(SdkBackend("2f_85", sdk.profile_named("2f_85"), lambda: attempts.append(1)))
        return {GRIPPER_NAME: backends[-1]}

    service = GripperService(
        provider, lambda model, port: GripperConfiguration(model=model, port=port, detail="", backend=REAL_BACKEND)
    )
    service.list_grippers()

    service.configure("2f_140", "/dev/ttyUSB1")

    with pytest.raises(ConfigurationError) as error:
        backends[0].read_state()
    assert "Repeat the call" in str(error.value)
    assert attempts == []


def test_a_configuration_waits_for_the_connection_being_made_and_is_then_refused():
    started, release, answers, attempts = threading.Event(), threading.Event(), [], []

    def connect():
        attempts.append(1)
        started.set()
        release.wait(5)
        return sdk.make_fake_gripper()

    service, _, configured = configured_service(SdkBackend("2f_85", sdk.profile_named("2f_85"), connect))
    first_call = threading.Thread(target=service.get_health, args=(GRIPPER_NAME,))
    first_call.start()
    assert started.wait(5)

    def configure():
        try:
            service.configure("2f_140", "/dev/ttyUSB1")
        except ConfigurationError as error:
            answers.append(error)

    attempt = threading.Thread(target=configure)
    attempt.start()
    release.set()
    first_call.join(5)
    attempt.join(5)

    assert len(answers) == 1 and "restart" in str(answers[0]).lower()
    assert configured == [] and attempts == [1]
