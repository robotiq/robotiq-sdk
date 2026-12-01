import os
import sys

import pytest
import robotiq_grippers as sdk
from fastmcp.exceptions import ToolError

from robotiq_mcp.errors import DiscoveryError
from robotiq_mcp.two_finger import open_gripper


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


def test_a_port_the_user_cannot_open_is_reported_with_the_real_sdk_text(tmp_path):
    if sys.platform == "win32" or os.geteuid() == 0:
        pytest.skip("root can open any file")
    locked = tmp_path / "ttyLOCKED"
    locked.write_text("")
    locked.chmod(0)

    with pytest.raises(DiscoveryError) as raised:
        open_gripper(str(locked), platform="linux")

    assert "dialout" in str(raised.value)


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


def test_a_gripper_that_does_not_answer_may_be_held_by_another_program(monkeypatch):
    monkeypatch.setattr(sdk, "Gripper", failing_with(sdk.DriverException("DriverException: no gripper answered")))

    with pytest.raises(DiscoveryError, match="other program"):
        open_gripper("/dev/ttyUSB0")


def test_the_discovery_errors_are_tool_errors_so_that_their_text_is_never_masked():
    assert issubclass(DiscoveryError, ToolError)
