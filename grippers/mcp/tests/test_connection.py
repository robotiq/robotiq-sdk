import os
import pty
import sys
from types import SimpleNamespace

import pytest
import robotiq_grippers as sdk
from fastmcp.exceptions import ToolError

from robotiq_mcp import connection
from robotiq_mcp.connection import MODELS, TESTED_MODELS, UNTESTED_MODELS, configure, discover, open_gripper
from robotiq_mcp.defaults import GRIPPER_NAME, REAL_BACKEND, SIMULATED_BACKEND
from robotiq_mcp.discovery import discover_grippers
from robotiq_mcp.errors import DiscoveryError
from robotiq_mcp.service import GripperService

FTDI = SimpleNamespace(device="/dev/ttyUSB0", vid=0x0403)
OTHER_FTDI = SimpleNamespace(device="/dev/ttyUSB1", vid=0x0403)
BLUETOOTH = SimpleNamespace(device="/dev/cu.Bluetooth", vid=None)
ARDUINO = SimpleNamespace(device="/dev/ttyACM0", vid=0x2341)
MODEL = {"ROBOTIQ_GRIPPER_MODEL": "2f_85"}
SIMULATED = MODEL | {"ROBOTIQ_GRIPPER_SIMULATED": "1"}


def ports(*found):
    return lambda: list(found)


def opened(log):
    def open_port(port):
        log.append(port)
        return sdk.make_fake_gripper()

    return open_port


def test_the_models_are_the_names_the_sdk_lists_and_the_tested_ones_are_among_them():
    assert tuple(sdk.profile_names()) == MODELS
    assert set(TESTED_MODELS) <= set(MODELS)
    assert set(UNTESTED_MODELS) == set(MODELS) - set(TESTED_MODELS)


@pytest.mark.parametrize("name", MODELS)
def test_each_model_gives_a_backend_with_the_ranges_of_its_profile(name):
    backend = discover({"ROBOTIQ_GRIPPER_MODEL": name}, list_ports=ports(FTDI), open_port=opened([]))

    profile = sdk.profile_named(name)
    assert (backend.name, backend.model) == ("sdk", name)
    assert backend.opening_range_mm() == pytest.approx((profile.min_opening * 1000, profile.max_opening * 1000))


def test_a_missing_model_tells_claude_to_ask_the_user_and_how_to_name_it():
    with pytest.raises(DiscoveryError) as error:
        discover({}, list_ports=ports(FTDI))

    message = str(error.value)
    assert "Ask the user" in message
    assert "ROBOTIQ_GRIPPER_MODEL" in message
    assert "2f_85" in message and "2f_140" in message


def test_a_missing_model_tells_claude_never_to_guess_and_to_use_the_configure_tool():
    with pytest.raises(DiscoveryError) as error:
        discover({}, list_ports=ports(FTDI))

    message = str(error.value)
    assert "never guess" in message
    assert "gripper_configure" in message


def test_an_unknown_model_tells_claude_to_ask_the_user_and_to_use_the_configure_tool():
    with pytest.raises(DiscoveryError) as error:
        discover({"ROBOTIQ_GRIPPER_MODEL": "2f_90"}, list_ports=ports(FTDI))

    assert "gripper_configure" in str(error.value)


def test_a_missing_or_ambiguous_port_tells_claude_to_ask_the_user_and_to_use_the_configure_tool():
    for found in ((BLUETOOTH,), (FTDI, OTHER_FTDI)):
        backend = discover(MODEL, list_ports=ports(*found), open_port=opened([]))

        with pytest.raises(DiscoveryError) as error:
            backend.health()

        assert "gripper_configure" in str(error.value)


def test_an_unknown_model_lists_the_known_names():
    with pytest.raises(DiscoveryError, match="Unknown gripper model '2f_90'") as error:
        discover({"ROBOTIQ_GRIPPER_MODEL": "2f_90"}, list_ports=ports(FTDI))

    assert all(name in str(error.value) for name in MODELS)


def test_discovery_looks_at_no_port_until_the_gripper_is_needed():
    searches, opens = [], []
    backend = discover(MODEL, list_ports=lambda: searches.append(1) or [FTDI], open_port=opened(opens))
    assert (searches, opens) == ([], [])

    backend.health()

    assert (searches, opens) == ([1], ["/dev/ttyUSB0"])


def test_a_simulated_gripper_is_a_backend_of_its_own_that_looks_at_no_port():
    searches, opens = [], []
    backend = discover(SIMULATED, list_ports=lambda: searches.append(1) or [FTDI], open_port=opened(opens))

    health = backend.health()

    assert (backend.name, backend.model) == (SIMULATED_BACKEND, "2f_85")
    assert health.reachable
    assert (searches, opens) == ([], [])


def test_a_simulated_gripper_ignores_a_port_named_in_the_environment():
    opens = []
    backend = discover(SIMULATED | {"ROBOTIQ_GRIPPER_PORT": "/dev/ttyUSB7"}, open_port=opened(opens))

    backend.health()

    assert opens == []


def test_a_simulated_gripper_still_needs_the_model():
    with pytest.raises(DiscoveryError, match="model is not set"):
        discover({"ROBOTIQ_GRIPPER_SIMULATED": "1"})


@pytest.mark.parametrize("value", ["", "0"])
def test_a_simulation_that_is_off_leaves_the_real_gripper_in_use(value):
    opens = []
    backend = discover(MODEL | {"ROBOTIQ_GRIPPER_SIMULATED": value}, list_ports=ports(FTDI), open_port=opened(opens))

    backend.health()

    assert backend.name == REAL_BACKEND
    assert opens == ["/dev/ttyUSB0"]


@pytest.mark.parametrize("value", ["true", "True", "TRUE", "yes", "2", "simulated", " 1", "1 ", "01", " ", "1\n"])
def test_any_other_value_is_refused_rather_than_guessed_at(value):
    with pytest.raises(DiscoveryError) as error:
        discover(MODEL | {"ROBOTIQ_GRIPPER_SIMULATED": value}, list_ports=ports(FTDI))

    assert str(error.value) == connection.BAD_SIMULATED_VALUE.format(value=value)


@pytest.mark.parametrize(
    "name",
    ["ROBOTIQ_GRIPPER_SIMULATE", "ROBOTIQ_GRIPPER_SIMULATION", "ROBOTIQ_GRIPPER_SIM", "robotiq_gripper_simulated"],
)
def test_a_mistyped_name_of_the_variable_is_refused_rather_than_read_as_a_real_gripper(name):
    with pytest.raises(DiscoveryError) as error:
        discover(MODEL | {name: "1"}, list_ports=ports(FTDI))

    assert str(error.value) == connection.MISTYPED_SIMULATED_NAME.format(names=name)


def test_the_backend_labels_are_the_documented_values():
    assert (REAL_BACKEND, SIMULATED_BACKEND) == ("sdk", "simulated")


@pytest.mark.parametrize(("model", "widest"), [("2f_85", 85.0), ("2f_140", 140.0)])
def test_a_simulated_gripper_has_the_openings_of_the_configured_model(model, widest):
    backend = discover({"ROBOTIQ_GRIPPER_MODEL": model, "ROBOTIQ_GRIPPER_SIMULATED": "1"})

    backend.activate()
    motion = backend.move_to(widest, 0.2, backend.speed_range_mm_s()[1], 10.0)

    assert (backend.model, backend.opening_range_mm()) == (model, (0.0, widest))
    assert (motion.outcome, motion.final_opening_mm) == ("reached", pytest.approx(widest, abs=0.5))


def test_a_simulated_gripper_still_refuses_an_unknown_model():
    with pytest.raises(DiscoveryError, match="Unknown gripper model 'nope'"):
        discover({"ROBOTIQ_GRIPPER_MODEL": "nope", "ROBOTIQ_GRIPPER_SIMULATED": "1"})


def test_a_missing_model_is_reported_before_a_bad_simulation_value():
    with pytest.raises(DiscoveryError, match="model is not set"):
        discover({"ROBOTIQ_GRIPPER_SIMULATED": "true"})


def test_a_simulated_gripper_is_listed_under_a_name_that_a_real_server_does_not_know():
    simulated_name = next(iter(discover_grippers(SIMULATED)))
    real = GripperService(lambda: discover_grippers(MODEL))

    assert simulated_name == f"{GRIPPER_NAME}_{SIMULATED_BACKEND}"
    with pytest.raises(ToolError, match=f"Unknown gripper '{simulated_name}'. Available: {GRIPPER_NAME}$"):
        real.require_known(simulated_name)


def test_a_bad_simulation_value_is_refused_even_when_a_port_is_named():
    with pytest.raises(DiscoveryError, match="neither 1 nor 0"):
        discover(MODEL | {"ROBOTIQ_GRIPPER_SIMULATED": "on", "ROBOTIQ_GRIPPER_PORT": "COM7"}, list_ports=ports(FTDI))


def test_a_server_recovers_only_when_asked_unless_the_environment_says_otherwise():
    assert discover(MODEL, list_ports=ports(FTDI)).recover_unasked is False
    assert discover(MODEL | {"ROBOTIQ_GRIPPER_RECOVER_UNASKED": "0"}, list_ports=ports(FTDI)).recover_unasked is False
    assert discover(MODEL | {"ROBOTIQ_GRIPPER_RECOVER_UNASKED": ""}, list_ports=ports(FTDI)).recover_unasked is False
    assert discover(MODEL | {"ROBOTIQ_GRIPPER_RECOVER_UNASKED": "1"}, list_ports=ports(FTDI)).recover_unasked is True
    assert discover(SIMULATED | {"ROBOTIQ_GRIPPER_RECOVER_UNASKED": "1"}).recover_unasked is False


@pytest.mark.parametrize("value", ["true", "True", "TRUE", "yes", "on", "2", "unasked", " 1", "1 ", "01", " ", "1\n"])
def test_a_bad_recover_unasked_value_is_refused_rather_than_read_as_off(value):
    environment = MODEL | {"ROBOTIQ_GRIPPER_RECOVER_UNASKED": value}
    message = connection.BAD_RECOVER_UNASKED_VALUE.format(value=value)

    with pytest.raises(DiscoveryError) as asked:
        connection.recover_unasked_requested(environment)
    with pytest.raises(DiscoveryError) as real:
        discover(environment, list_ports=ports(FTDI))
    with pytest.raises(DiscoveryError) as simulated:
        discover(SIMULATED | {"ROBOTIQ_GRIPPER_RECOVER_UNASKED": value})

    assert [str(error.value) for error in (asked, real, simulated)] == [message] * 3
    assert "ROBOTIQ_GRIPPER_RECOVER_UNASKED" in message


def test_a_port_named_in_the_environment_is_used_without_looking_for_one():
    opens = []
    environment = MODEL | {"ROBOTIQ_GRIPPER_PORT": "COM7"}
    backend = discover(environment, list_ports=ports(FTDI, OTHER_FTDI), open_port=opened(opens))

    backend.health()

    assert opens == ["COM7"]


def test_the_only_ftdi_port_is_used_among_other_serial_ports():
    opens = []
    backend = discover(MODEL, list_ports=ports(BLUETOOTH, ARDUINO, FTDI), open_port=opened(opens))

    backend.health()

    assert opens == ["/dev/ttyUSB0"]


def test_no_ftdi_port_lists_the_usb_serial_ports_present_and_names_the_variable():
    backend = discover(MODEL, list_ports=ports(BLUETOOTH, ARDUINO), open_port=opened([]))

    with pytest.raises(DiscoveryError) as error:
        backend.health()

    message = str(error.value)
    assert "ROBOTIQ_GRIPPER_PORT" in message
    assert "/dev/ttyACM0" in message
    assert "Bluetooth" not in message


@pytest.mark.parametrize("found", [(), (BLUETOOTH,)])
def test_no_usb_serial_port_at_all_says_so(found):
    backend = discover(MODEL, list_ports=ports(*found), open_port=opened([]))

    with pytest.raises(DiscoveryError, match=r"USB serial ports found: none"):
        backend.health()


def test_a_usb_port_with_a_vendor_id_of_zero_is_still_listed():
    backend = discover(MODEL, list_ports=ports(SimpleNamespace(device="/dev/ttyUSB9", vid=0)), open_port=opened([]))

    with pytest.raises(DiscoveryError, match="/dev/ttyUSB9"):
        backend.health()


def test_several_ftdi_ports_are_listed_and_none_is_guessed():
    opens = []
    backend = discover(MODEL, list_ports=ports(FTDI, OTHER_FTDI), open_port=opened(opens))

    with pytest.raises(DiscoveryError, match="Several") as error:
        backend.health()

    assert "/dev/ttyUSB0" in str(error.value) and "/dev/ttyUSB1" in str(error.value)
    assert "ROBOTIQ_GRIPPER_PORT" in str(error.value)
    assert opens == []


def test_a_gripper_plugged_in_later_is_found_by_the_next_call():
    found = []
    backend = discover(MODEL, list_ports=lambda: found, open_port=opened([]))
    with pytest.raises(DiscoveryError):
        backend.health()

    found.append(FTDI)

    assert backend.health().reachable is True


def failing_with(error):
    def raise_it(_config):
        raise error

    return raise_it


@pytest.mark.parametrize("text", ["Device or resource busy", "Access is denied."])
def test_a_port_held_by_another_program_says_to_close_it(monkeypatch, text):
    error = sdk.SerialIOException(f"SerialIOException: opening serial port '/dev/ttyUSB0': {text}")
    monkeypatch.setattr(sdk, "Gripper", failing_with(error))

    with pytest.raises(DiscoveryError) as raised:
        open_gripper("/dev/ttyUSB0")

    assert "in use by another program" in str(raised.value)
    assert "Close it" in str(raised.value)


def test_a_permission_error_on_linux_recalls_the_dialout_group(monkeypatch):
    error = sdk.SerialIOException("SerialIOException: opening serial port '/dev/ttyUSB0': Permission denied")
    monkeypatch.setattr(sdk, "Gripper", failing_with(error))

    with pytest.raises(DiscoveryError, match="dialout"):
        open_gripper("/dev/ttyUSB0", platform="linux")


def test_a_permission_error_elsewhere_gives_the_sdk_message(monkeypatch):
    error = sdk.SerialIOException("SerialIOException: opening serial port '/dev/cu.usb': Permission denied")
    monkeypatch.setattr(sdk, "Gripper", failing_with(error))

    with pytest.raises(DiscoveryError) as raised:
        open_gripper("/dev/cu.usb", platform="darwin")

    assert "dialout" not in str(raised.value)
    assert "Permission denied" in str(raised.value)


def test_a_gripper_that_does_not_answer_names_the_port(monkeypatch):
    monkeypatch.setattr(sdk, "Gripper", failing_with(sdk.DriverException("no response")))

    with pytest.raises(DiscoveryError, match="/dev/ttyUSB0 opened but no gripper answered"):
        open_gripper("/dev/ttyUSB0")


def test_a_port_that_does_not_exist_is_reported_by_the_real_sdk():
    with pytest.raises(DiscoveryError, match="/dev/robotiq-does-not-exist"):
        open_gripper("/dev/robotiq-does-not-exist")


def test_the_port_is_set_in_the_connection_config(monkeypatch):
    configs = []

    def gripper(config):
        configs.append(config)
        return sdk.make_fake_gripper()

    monkeypatch.setattr(sdk, "Gripper", gripper)

    assert open_gripper("/dev/ttyUSB0") is not None
    assert configs[0].serial.port == "/dev/ttyUSB0"


def test_the_grippers_found_are_named_for_the_tools():
    backends = discover_grippers(MODEL)

    assert list(backends) == [GRIPPER_NAME]
    assert backends[GRIPPER_NAME].model == "2f_85"


def test_a_failed_discovery_reaches_the_caller():
    with pytest.raises(DiscoveryError, match="Ask the user"):
        discover_grippers({})


def test_the_missing_model_message_names_every_model():
    with pytest.raises(DiscoveryError) as error:
        discover({}, list_ports=ports(FTDI))

    assert all(name in str(error.value) for name in MODELS)


def test_an_empty_model_is_a_missing_model():
    with pytest.raises(DiscoveryError, match="Ask the user"):
        discover({"ROBOTIQ_GRIPPER_MODEL": ""}, list_ports=ports(FTDI))


def test_an_empty_port_is_no_port_and_the_only_ftdi_port_is_used():
    opens = []
    environment = MODEL | {"ROBOTIQ_GRIPPER_PORT": ""}
    backend = discover(environment, list_ports=ports(FTDI), open_port=opened(opens))

    backend.health()

    assert opens == ["/dev/ttyUSB0"]


def test_a_port_the_user_cannot_open_is_reported_with_the_real_sdk_text(tmp_path):
    if sys.platform == "win32" or os.geteuid() == 0:
        pytest.skip("root can open any file")
    locked = tmp_path / "ttyLOCKED"
    locked.write_text("")
    locked.chmod(0)

    with pytest.raises(DiscoveryError) as raised:
        open_gripper(str(locked), platform="linux")

    assert "dialout" in str(raised.value)


def test_the_machine_port_list_is_what_the_discovery_reads_by_default(monkeypatch):
    opens = []
    monkeypatch.setattr(connection, "comports", lambda: [FTDI])
    backend = discover(MODEL, open_port=opened(opens))

    backend.health()

    assert opens == ["/dev/ttyUSB0"]


def test_the_exception_names_and_the_doubled_full_stop_of_the_sdk_are_not_shown_to_the_model(monkeypatch):
    silent = sdk.DriverException(
        "DriverException: no gripper answered the initial status read - last attempt: "
        "DriverException: readStatus failed: transport error.."
    )
    monkeypatch.setattr(sdk, "Gripper", failing_with(silent))

    with pytest.raises(DiscoveryError) as raised:
        open_gripper("/dev/ttyUSB0")

    message = str(raised.value)
    assert "Exception" not in message
    assert "readStatus failed: transport error" in message
    assert ".." not in message


def test_a_missing_port_is_reported_without_the_sdk_class_name(monkeypatch):
    missing = sdk.SerialIOException("SerialIOException: no serial port named '/dev/nope' (is the device connected?)")
    monkeypatch.setattr(sdk, "Gripper", failing_with(missing))

    with pytest.raises(DiscoveryError, match=r"Could not open /dev/nope: no serial port named '/dev/nope'") as raised:
        open_gripper("/dev/nope")

    assert "Exception" not in str(raised.value)


def test_an_unknown_model_tells_claude_to_ask_the_user_and_when_the_change_applies():
    with pytest.raises(DiscoveryError) as error:
        discover({"ROBOTIQ_GRIPPER_MODEL": "2F-85"}, list_ports=ports(FTDI))

    assert "Ask the user" in str(error.value)
    assert "/mcp" in str(error.value)


def test_a_gripper_that_does_not_answer_may_be_held_by_another_program(monkeypatch):
    monkeypatch.setattr(sdk, "Gripper", failing_with(sdk.DriverException("DriverException: no gripper answered")))

    with pytest.raises(DiscoveryError, match="other program"):
        open_gripper("/dev/ttyUSB0")


def test_a_port_named_in_the_environment_does_not_list_the_machine_ports():
    opens = []

    def refuse():
        raise AssertionError("the ports were listed")

    backend = discover(MODEL | {"ROBOTIQ_GRIPPER_PORT": "COM7"}, list_ports=refuse, open_port=opened(opens))
    backend.health()

    assert opens == ["COM7"]


def test_the_discovery_errors_are_tool_errors_so_that_their_text_is_never_masked():
    assert issubclass(DiscoveryError, ToolError)


def test_configuring_sets_the_model_and_the_port_in_the_environment():
    environment = {}

    result = configure(environment, "2f_140", "/dev/ttyUSB1", list_ports=ports(FTDI, OTHER_FTDI))

    assert environment == {"ROBOTIQ_GRIPPER_MODEL": "2f_140", "ROBOTIQ_GRIPPER_PORT": "/dev/ttyUSB1"}
    assert (result.model, result.port, result.backend) == ("2f_140", "/dev/ttyUSB1", REAL_BACKEND)
    assert result.detail


def test_configuring_a_simulated_gripper_takes_the_model_alone():
    environment = dict(SIMULATED)

    result = configure(environment, "2f_140", None, list_ports=ports())

    assert (result.model, result.port, result.backend) == ("2f_140", None, SIMULATED_BACKEND)
    assert connection.SIMULATED_NEEDS_NO_PORT in result.detail
    assert discover(environment).opening_range_mm() == (0.0, 140.0)


def test_a_port_given_for_a_simulated_gripper_is_not_checked_stored_or_reported_back():
    environment = SIMULATED | {"ROBOTIQ_GRIPPER_PORT": "/dev/ttyUSB7"}

    result = configure(environment, "2f_85", "/dev/ttyUSB0", list_ports=ports())

    assert (result.port, result.backend) == (None, SIMULATED_BACKEND)
    assert environment["ROBOTIQ_GRIPPER_PORT"] == "/dev/ttyUSB7"
    assert connection.SIMULATED_NEEDS_NO_PORT in result.detail
    assert "replaced" not in result.detail


def test_configuring_without_a_port_leaves_the_port_as_it_is():
    environment = {"ROBOTIQ_GRIPPER_PORT": "/dev/ttyUSB1"}

    configure(environment, "2f_85", None)

    assert environment == {"ROBOTIQ_GRIPPER_MODEL": "2f_85", "ROBOTIQ_GRIPPER_PORT": "/dev/ttyUSB1"}


def test_the_result_reports_a_port_that_was_kept():
    result = configure({"ROBOTIQ_GRIPPER_PORT": "/dev/ttyUSB1"}, "2f_85", None)

    assert result.port == "/dev/ttyUSB1"


def test_an_empty_port_goes_back_to_detecting_the_port():
    environment = {"ROBOTIQ_GRIPPER_PORT": "/dev/ttyUSB1"}

    result = configure(environment, "2f_85", "")

    assert result.port is None
    assert connection.resolve_port(environment, ports(FTDI)) == "/dev/ttyUSB0"


def test_configuring_an_unknown_model_changes_nothing_and_lists_the_known_names():
    environment = {"ROBOTIQ_GRIPPER_MODEL": "2f_85"}

    with pytest.raises(DiscoveryError) as error:
        configure(environment, "2f_90", "/dev/ttyUSB1", list_ports=ports(FTDI, OTHER_FTDI))

    assert environment == {"ROBOTIQ_GRIPPER_MODEL": "2f_85"}
    assert all(name in str(error.value) for name in MODELS)


def test_what_was_configured_is_what_discovery_uses():
    environment = {}
    configure(environment, "2f_140", None)

    backend = discover(environment, list_ports=ports(FTDI), open_port=opened([]))

    assert backend.model == "2f_140"


@pytest.fixture
def pty_name():
    master, slave = pty.openpty()
    yield os.ttyname(slave)
    os.close(master)
    os.close(slave)


@pytest.mark.parametrize("port", ["/dev/sda", "/dev/cu.Bluetooth", "ttyUSB0", "relative/ttyUSB0"])
def test_a_port_that_is_not_a_serial_port_of_this_computer_changes_nothing_and_lists_those_found(port):
    environment = {"ROBOTIQ_GRIPPER_MODEL": "2f_85", "ROBOTIQ_GRIPPER_PORT": "/dev/ttyUSB0"}

    with pytest.raises(DiscoveryError) as error:
        configure(environment, "2f_140", port, list_ports=ports(FTDI, BLUETOOTH))

    assert environment == {"ROBOTIQ_GRIPPER_MODEL": "2f_85", "ROBOTIQ_GRIPPER_PORT": "/dev/ttyUSB0"}
    assert "USB serial ports found: /dev/ttyUSB0." in str(error.value)


def test_a_regular_file_is_not_accepted_as_a_port(tmp_path):
    environment = {}
    not_a_port = tmp_path / "ttyUSB7"
    not_a_port.write_text("")

    with pytest.raises(DiscoveryError):
        configure(environment, "2f_85", str(not_a_port), list_ports=ports(FTDI))

    assert environment == {}


def test_the_stable_name_of_a_listed_port_is_accepted_as_that_port(tmp_path):
    listed = tmp_path / "ttyUSB0"
    listed.write_text("")
    stable = tmp_path / "usb-FTDI_adapter-if00-port0"
    stable.symlink_to(listed)
    environment = {}

    result = configure(
        environment, "2f_85", str(stable), list_ports=ports(SimpleNamespace(device=str(listed), vid=0x0403))
    )

    assert result.port == str(stable)
    assert environment["ROBOTIQ_GRIPPER_PORT"] == str(stable)


def test_a_pseudo_terminal_that_the_computer_does_not_list_is_accepted(pty_name, tmp_path):
    link = tmp_path / "ttyUR"
    link.symlink_to(pty_name)
    environment = {}

    for named in (pty_name, str(link)):
        assert configure(environment, "2f_85", named, list_ports=ports()).port == named


def test_a_computer_with_no_usb_serial_port_says_so_when_a_port_is_named():
    with pytest.raises(DiscoveryError, match="USB serial ports found: none"):
        configure({}, "2f_85", "/dev/ttyUSB0", list_ports=ports(BLUETOOTH))


@pytest.mark.parametrize("named", ["", "  ", "2F_85", "2f-85", "2f_90"])
def test_a_name_that_is_not_a_model_is_refused_without_telling_claude_to_ask_what_the_user_already_said(named):
    environment = {}

    with pytest.raises(DiscoveryError) as error:
        configure(environment, named, None)

    message = str(error.value)
    assert environment == {}
    assert all(name in message for name in MODELS)
    assert "reconnected" not in message
    assert "Ask the user which Robotiq gripper model they have" not in message


def test_what_the_configuration_replaced_is_said_in_the_detail():
    environment = {"ROBOTIQ_GRIPPER_MODEL": "2f_85", "ROBOTIQ_GRIPPER_PORT": "/dev/ttyUSB1"}

    result = configure(environment, "2f_140", "/dev/ttyUSB0", list_ports=ports(FTDI, OTHER_FTDI))

    assert "replaced the model 2f_85 and the port /dev/ttyUSB1" in result.detail


def test_a_configuration_that_changes_nothing_says_nothing_was_replaced():
    environment = {"ROBOTIQ_GRIPPER_MODEL": "2f_85"}

    assert "replaced" not in configure(environment, "2f_85", None).detail


def test_any_usb_serial_port_may_be_named_not_only_an_ftdi_one():
    environment = {}

    configure(environment, "2f_85", ARDUINO.device, list_ports=ports(ARDUINO))

    assert environment["ROBOTIQ_GRIPPER_PORT"] == "/dev/ttyACM0"


def test_a_backend_keeps_the_port_it_was_discovered_with_when_the_environment_changes_later():
    environment = MODEL | {"ROBOTIQ_GRIPPER_PORT": "COM7"}
    opens = []
    backend = discover(environment, list_ports=ports(FTDI), open_port=opened(opens))

    environment["ROBOTIQ_GRIPPER_PORT"] = "COM8"
    backend.health()

    assert opens == ["COM7"]
