import datetime
import json
import os
import pathlib
import sys

import pytest

import robotiq_grippers as rg
from robotiq_grippers import _core


def device_profiles():
    here = pathlib.Path(__file__).resolve()
    for root in (here.parents[2] / "sdk_cpp", here.parents[1] / "grippers" / "sdk_cpp"):
        data = root / "data" / "device_profiles.json"
        if data.is_file():
            return data
    raise FileNotFoundError("device_profiles.json is not in the repository nor in the sdist next to these tests")


def test_a_fake_gripper_needs_no_argument_and_comes_up_operational():
    assert rg.make_fake_gripper().connection_state() == rg.ConnectionState.Operational


def test_activate_takes_a_default_and_a_keyword_timeout(idle_gripper):
    assert rg.activate(idle_gripper) == rg.ActivationResult.Activated
    assert rg.activate(idle_gripper, timeout=datetime.timedelta(seconds=5)) == rg.ActivationResult.AlreadyActive


def test_connection_config_defaults_and_assignment():
    config = rg.ConnectionConfig()
    assert config.modbus_slave_address == 0x09
    assert config.connection_frequency == 100.0
    assert config.serial.baudrate == 115200
    config.modbus_slave_address = 0x0A
    config.serial.baudrate = 57600
    config.serial.port = "/dev/ttyUSB0"
    config.serial.timeout = datetime.timedelta(milliseconds=250)
    config.serial.latency_timer_ms = 4
    assert config.modbus_slave_address == 0x0A
    assert config.serial.baudrate == 57600
    assert config.serial.port == "/dev/ttyUSB0"
    assert config.serial.timeout == datetime.timedelta(milliseconds=250)
    assert config.serial.latency_timer_ms == 4


def test_profile_named_returns_a_shipped_profile(profile):
    assert profile.min_speed == pytest.approx(0.02)
    assert profile.max_speed == pytest.approx(0.15)
    assert profile.min_opening == 0.0
    assert profile.max_opening == pytest.approx(0.085)
    assert (profile.open_position, profile.closed_position) == (3, 230)
    assert profile.knuckle_angle_per_count == pytest.approx(0.7929 / 227)


def test_profile_named_returns_none_for_an_unknown_name():
    assert rg.profile_named("no_such_gripper") is None


def test_profile_names_lists_the_shipped_profiles_in_the_order_of_the_data_file():
    shipped = [entry["name"] for entry in json.loads(device_profiles().read_text())["profiles"]]

    assert rg.profile_names() == shipped


def test_every_profile_name_finds_its_profile():
    assert all(rg.profile_named(name) is not None for name in rg.profile_names())


def test_device_profile_methods_and_read_only_fields(profile):
    assert profile.opening_range() == pytest.approx(profile.max_opening - profile.min_opening)
    assert profile.register_position_range() == profile.closed_position - profile.open_position
    assert profile.has_knuckle()
    assert profile.knuckle_angle_range() > 0
    assert not rg.profile_named("hand_e").has_knuckle()
    with pytest.raises(AttributeError):
        profile.max_opening = 1.0


def test_negative_frequency_raises_driver_exception():
    config = rg.ConnectionConfig()
    config.connection_frequency = -1.0
    with pytest.raises(rg.DriverException, match="exchange frequency"):
        rg.make_fake_gripper(config)


def test_missing_port_raises_serial_io_exception():
    config = rg.ConnectionConfig()
    config.serial.port = "/dev/does-not-exist"
    with pytest.raises(rg.SerialIOException, match="no serial port named"):
        rg.Gripper(config)


def test_a_base_class_catches_both_sdk_exceptions():
    config = rg.ConnectionConfig()
    config.connection_frequency = -1.0
    with pytest.raises(rg.GripperError):
        rg.make_fake_gripper(config)
    config = rg.ConnectionConfig()
    config.serial.port = "/dev/does-not-exist"
    with pytest.raises(rg.GripperError):
        rg.Gripper(config)


def test_other_errors_are_not_gripper_errors():
    with pytest.raises(TypeError) as raised:
        rg.profile_named(None)
    assert not isinstance(raised.value, rg.GripperError)


def test_every_public_name_of_the_module_is_exported():
    public = {name for name in dir(_core) if not name.startswith("_")}
    assert public - {"open", "close"} == set(rg.__all__)
    assert all(hasattr(rg, name) for name in rg.__all__)
    assert rg.open is _core.open
    assert rg.close is _core.close


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pty")
def test_blocking_constructor_releases_the_gil(ticks_during):
    try:
        master, slave = os.openpty()
    except OSError:
        pytest.skip("no pty available")
    try:
        config = rg.ConnectionConfig()
        config.serial.port = os.ttyname(slave)

        def construct():
            with pytest.raises(rg.DriverException):
                rg.Gripper(config)

        ticks, elapsed = ticks_during(construct)
        assert elapsed > 0.1, "the silent pty must make the constructor block"
        assert ticks >= 3, "another thread starved while the constructor blocked"
    finally:
        os.close(master)
        os.close(slave)
