import io
import signal
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("serial")

from fake_serial import TH100032_DEVICE_INFO, FakeSerial, reply
import quick_connect
from protocol import SensorData
from quick_connect import SensorMonitor


def connected_monitor(firmware_version, port):
    monitor = SensorMonitor()
    monitor.serial_port = port
    monitor.firmware_version = firmware_version
    return monitor


def test_prints_the_device_info_at_connection(capsys):
    monitor = connected_monitor("2.2.0", FakeSerial(answers={0xE4: reply(0xE4, TH100032_DEVICE_INFO)}))

    monitor.read_devices_info()

    out = capsys.readouterr().out
    assert "Hub      Hub     hardware revision not programmed  serial TH100032     year 2026" in out
    assert "Finger 1 TSF-85  hardware revision 2.3.1           serial TSF85-23053  year 2026" in out


def test_connect_reads_the_firmware_version_then_the_device_info(monkeypatch, capsys):
    port = FakeSerial(answers={0xE3: reply(0xE3, b"2.3.1\x00"), 0xE4: reply(0xE4, TH100032_DEVICE_INFO)})
    monkeypatch.setattr("quick_connect.serial.Serial", lambda **settings: port)
    monkeypatch.setattr("quick_connect.time.sleep", lambda seconds: None)
    monitor = SensorMonitor()

    assert monitor.connect("/dev/ttyFAKE")

    assert port.written == bytes([0x9A, 0x00, 0xE3, 0x00, 0x9A, 0x00, 0xE4, 0x00])
    assert "Finger 0 TSF-85  hardware revision 2.3.1" in capsys.readouterr().out


@pytest.mark.parametrize("version", ["1.5.0", "2.0.0"])
def test_does_not_ask_firmware_before_2_1_0_for_the_device_info(version, capsys):
    port = FakeSerial()
    monitor = connected_monitor(version, port)

    monitor.read_devices_info()

    assert port.written == b""
    assert "Hardware revision and serial numbers: not available before firmware 2.1.0" in capsys.readouterr().out


def test_says_when_a_recent_hub_does_not_answer(capsys):
    monitor = connected_monitor("2.2.0", FakeSerial())

    monitor.read_devices_info()

    assert "Hardware revision and serial numbers: no valid reply from the hub" in capsys.readouterr().out


def test_the_display_shows_the_device_info(monkeypatch):
    monitor = connected_monitor("2.2.0", FakeSerial(answers={0xE4: reply(0xE4, TH100032_DEVICE_INFO)}))
    monitor.read_devices_info()
    screen = io.StringIO()
    monkeypatch.setattr("sys.stdout", screen)

    monitor.display_sensor_data(SensorData())

    assert "Finger 0 TSF-85  hardware revision 2.3.1           serial TSF85-23130  year 2026" in screen.getvalue()


@pytest.fixture
def no_sensor(monkeypatch):
    """No tactile sensor plugged in; records what the web viewer is started with."""
    started = []
    monkeypatch.setattr(SensorMonitor, "find_sensor", lambda self: None)
    monkeypatch.setattr("quick_connect.serial.tools.list_ports.comports", lambda: [])
    monkeypatch.setattr("quick_connect.connect_ft_sensor", lambda args, skip_ports=(): None)
    monkeypatch.setitem(sys.modules, "web_viewer", SimpleNamespace(
        run_web_viewer=lambda monitor, **options: started.append((monitor, options))))
    return started


def run_main(monkeypatch, *arguments, gripper=None):
    monkeypatch.setattr("quick_connect.connect_gripper", lambda args, skip_ports=(): gripper)
    monkeypatch.setattr(sys, "argv", ["quick_connect.py", *arguments])
    return quick_connect.main()


def test_web_without_a_sensor_reports_it_and_shows_the_gripper(no_sensor, monkeypatch, capsys):
    gripper = SimpleNamespace(port="COM7")

    assert run_main(monkeypatch, "--web", gripper=gripper) == 0

    assert "Error: Tactile sensor not found!" in capsys.readouterr().out
    [(monitor, options)] = no_sensor
    assert monitor is None
    assert options["gripper"] is gripper
    assert options["tactile_missing"] is True


def test_no_tsf_does_not_report_a_missing_sensor(no_sensor, monkeypatch, capsys):
    assert run_main(monkeypatch, "--no-tsf", gripper=SimpleNamespace(port="COM7")) == 0

    assert "Tactile sensor not found" not in capsys.readouterr().out
    [(_, options)] = no_sensor
    assert options["tactile_missing"] is False


def test_web_with_no_device_reports_the_sensor_then_the_gripper(no_sensor, monkeypatch, capsys):
    assert run_main(monkeypatch, "--web") == 1

    out = capsys.readouterr().out
    assert 0 <= out.find("Error: Tactile sensor not found!") < out.find("Error: no gripper found.")
    assert out.count("Available ports:") == 1
    assert no_sensor == []


@pytest.mark.parametrize("arguments", [[], ["--web", "--no-gripper"]])
def test_without_a_sensor_or_a_gripper_to_show_it_stops(arguments, no_sensor, monkeypatch, capsys):
    assert run_main(monkeypatch, *arguments) == 1

    out = capsys.readouterr().out
    assert "Error: Tactile sensor not found!" in out
    assert "gripper" not in out
    assert no_sensor == []


def test_ctrl_c_still_interrupts_the_gripper_search(no_sensor, monkeypatch):
    handlers = []
    before = signal.getsignal(signal.SIGINT)
    monkeypatch.setattr("quick_connect.run_gripper_only",
                        lambda args, **options: handlers.append(signal.getsignal(signal.SIGINT)) or 0)

    run_main(monkeypatch, "--web")

    assert handlers == [before]


def test_no_tsf_with_no_gripper_is_refused(no_sensor, monkeypatch, capsys):
    with pytest.raises(SystemExit) as stopped:
        run_main(monkeypatch, "--no-tsf", "--no-gripper")

    assert stopped.value.code == 2
    assert "--no-gripper" in capsys.readouterr().err
