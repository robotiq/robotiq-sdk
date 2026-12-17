import io

import pytest

pytest.importorskip("serial")

from fake_serial import TH100032_DEVICE_INFO, FakeSerial, reply
from protocol import ImuRange, SensorData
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


def test_connect_selects_the_imu_range_of_a_2_4_0_hub(monkeypatch, capsys):
    port = FakeSerial(answers={0xE3: reply(0xE3, b"2.4.0\x00"), 0xE4: reply(0xE4, TH100032_DEVICE_INFO),
                               0xE7: reply(0xE7, bytes([3, 3, 3, 3]))})
    monkeypatch.setattr("quick_connect.serial.Serial", lambda **settings: port)
    monkeypatch.setattr("quick_connect.time.sleep", lambda seconds: None)
    monitor = SensorMonitor()
    monitor.imu_range_wanted = ImuRange(3, 3)

    assert monitor.connect("/dev/ttyFAKE")

    assert port.written.endswith(bytes([0x9A, 0x00, 0xE7, 0x02, 0x03, 0x03]))
    assert monitor.imu_range_settable
    assert all(f.imu_range == ImuRange(3, 3) for f in monitor.parser.get_sensor_data().fingers)
    assert "IMU range: ±16 g / ±2000 dps" in capsys.readouterr().out


def test_connect_leaves_a_hub_before_2_4_0_at_the_default_imu_range(monkeypatch, capsys):
    port = FakeSerial(answers={0xE3: reply(0xE3, b"2.2.0\x00"), 0xE4: reply(0xE4, TH100032_DEVICE_INFO)})
    monkeypatch.setattr("quick_connect.serial.Serial", lambda **settings: port)
    monkeypatch.setattr("quick_connect.time.sleep", lambda seconds: None)
    monitor = SensorMonitor()

    assert monitor.connect("/dev/ttyFAKE")

    assert 0xE7 not in port.written[2::4]
    assert not monitor.imu_range_settable
    assert "IMU range: ±2 g / ±250 dps (firmware before 2.4.0 has no other)" in capsys.readouterr().out


def test_says_when_a_2_4_0_hub_does_not_answer_the_imu_range(monkeypatch, capsys):
    port = FakeSerial(answers={0xE3: reply(0xE3, b"2.4.0\x00")})
    monkeypatch.setattr("quick_connect.serial.Serial", lambda **settings: port)
    monkeypatch.setattr("quick_connect.time.sleep", lambda seconds: None)
    monitor = SensorMonitor()

    assert monitor.connect("/dev/ttyFAKE")

    assert not monitor.imu_range_settable
    assert "IMU range: the hub didn't answer, assuming ±2 g / ±250 dps" in capsys.readouterr().out


def test_a_range_requested_while_streaming_goes_out_with_the_next_read():
    port = FakeSerial(answers={0xE7: reply(0xE7, bytes([2, 2, 2, 2]))})
    monitor = connected_monitor("2.4.0", port)
    monitor.imu_range_settable = True
    monitor.connected_fingers = []
    monitor.request_imu_range(ImuRange(2, 2))

    def stop_after_one_pass(sensor_data):
        monitor.running = False
    monitor.running = True
    monitor.read_serial_data(stop_after_one_pass)

    assert bytes(port.written) == bytes([0x9A, 0x00, 0xE7, 0x02, 0x02, 0x02])
    assert monitor.parser.get_sensor_data().fingers[1].imu_range == ImuRange(2, 2)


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
