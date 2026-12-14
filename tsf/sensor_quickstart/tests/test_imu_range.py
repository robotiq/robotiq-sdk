import pytest

from fake_serial import FakeSerial, reply
import protocol
from protocol import (DEFAULT_IMU_RANGE, ImuRange, UsbPacketParser, parse_imu_range, read_imu_range,
                      set_imu_range, supports_imu_range)

MAX_RANGE = ImuRange(3, 3)


def stream_packet(data):
    return reply(0x58, data)


def accelerometer(finger, x, y, z):
    return bytes([0x30 | finger << 2]) + b"".join(v.to_bytes(2, "big", signed=True) for v in (x, y, z))


@pytest.mark.parametrize("code, accel_g, lsb_per_g, gyro_dps, lsb_per_dps", [
    (0, 2, 16384, 250, 131),
    (1, 4, 8192, 500, 65.5),
    (2, 8, 4096, 1000, 32.8),
    (3, 16, 2048, 2000, 16.4),
])
def test_scales_follow_the_datasheet(code, accel_g, lsb_per_g, gyro_dps, lsb_per_dps):
    imu_range = ImuRange(code, code)

    assert (imu_range.accel_g, imu_range.lsb_per_g) == (accel_g, lsb_per_g)
    assert (imu_range.gyro_dps, imu_range.lsb_per_dps) == (gyro_dps, lsb_per_dps)


def test_the_default_is_the_range_of_firmware_before_2_4_0():
    assert str(DEFAULT_IMU_RANGE) == "±2 g / ±250 dps"


def test_a_range_is_made_from_its_units():
    assert ImuRange.from_units(8, 2000) == ImuRange(2, 3)


@pytest.mark.parametrize("accel, gyro", [(4, 0), (0, 4), (-1, 0)])
def test_rejects_a_code_the_hub_does_not_have(accel, gyro):
    with pytest.raises(ValueError):
        ImuRange(accel, gyro)


def test_rejects_units_the_hub_does_not_have():
    with pytest.raises(ValueError):
        ImuRange.from_units(3, 250)


def test_parses_the_range_of_each_finger():
    assert parse_imu_range(bytes([0, 1, 2, 3])) == [ImuRange(0, 1), ImuRange(2, 3)]


def test_a_finger_reporting_0xff_has_no_known_range():
    assert parse_imu_range(bytes([3, 3, 0xFF, 0xFF])) == [MAX_RANGE, None]


def test_a_reply_of_the_wrong_size_is_not_a_range():
    assert parse_imu_range(bytes([0, 0])) is None


def test_reads_the_range_with_0xe6():
    port = FakeSerial(answers={0xE6: reply(0xE6, bytes([1, 1, 1, 1]))})

    assert read_imu_range(port) == [ImuRange(1, 1), ImuRange(1, 1)]
    assert bytes(port.written) == bytes([0x9A, 0x00, 0xE6, 0x00])


def test_sets_the_range_with_0xe7():
    port = FakeSerial(answers={0xE7: reply(0xE7, bytes([3, 3, 3, 3]))})

    assert set_imu_range(port, MAX_RANGE) == [MAX_RANGE, MAX_RANGE]
    assert bytes(port.written) == bytes([0x9A, 0x00, 0xE7, 0x02, 0x03, 0x03])


def test_a_hub_before_2_4_0_does_not_answer():
    assert set_imu_range(FakeSerial(), MAX_RANGE, timeout=0.05) is None


@pytest.mark.parametrize("version, supported", [
    ("2.2.0", False), ("2.3.1", False), ("2.4.0", True), ("3.0.0", True), ("", True),
])
def test_supports_the_range_from_firmware_2_4_0(version, supported):
    assert supports_imu_range(version) == supported


def test_the_parser_follows_a_range_reply_in_the_stream():
    parser = UsbPacketParser()
    stream = stream_packet(accelerometer(0, 0, 2048, 0))
    parser.parse_sensor_packet(reply(0xE7, bytes([3, 3, 3, 3])))

    parser.parse_sensor_packet(stream)

    finger = parser.get_sensor_data().fingers[0]
    assert finger.imu_range == MAX_RANGE
    assert finger.accelerometer[1] / finger.imu_range.lsb_per_g == 1.0


def test_a_range_reply_is_not_taken_for_samples():
    parser = UsbPacketParser()

    new_data = parser.parse_sensor_packet(reply(0xE7, bytes([3, 3, 3, 3])))

    assert new_data == [False, False]
    assert parser.get_sensor_data().fingers[0].accelerometer == [0, 0, 0]


def test_a_finger_reconnecting_takes_the_range_requested():
    parser = UsbPacketParser()
    parser.create_set_imu_range_command(MAX_RANGE)

    parser.parse_sensor_packet(reply(0xE7, bytes([3, 3, 0xFF, 0xFF])))

    assert [f.imu_range for f in parser.get_sensor_data().fingers] == [MAX_RANGE, MAX_RANGE]


def test_a_finger_of_unknown_range_keeps_its_own_without_a_request():
    parser = UsbPacketParser()

    parser.parse_sensor_packet(reply(0xE6, bytes([3, 3, 0xFF, 0xFF])))

    assert [f.imu_range for f in parser.get_sensor_data().fingers] == [MAX_RANGE, DEFAULT_IMU_RANGE]


def test_the_set_command_carries_the_codes():
    assert UsbPacketParser().create_set_imu_range_command(ImuRange(2, 1)) == bytes([0x9A, 0x00, 0xE7, 0x02, 2, 1])


def test_samples_between_a_set_and_its_reply_are_marked_settling():
    parser = UsbPacketParser()
    parser.create_set_imu_range_command(MAX_RANGE)
    stream = stream_packet(accelerometer(0, 0, 2048, 0))

    parser.parse_sensor_packet(stream)
    settling = [f.imu_range_settling for f in parser.get_sensor_data().fingers]
    parser.parse_sensor_packet(reply(0xE7, bytes([3, 3, 3, 3])))
    parser.parse_sensor_packet(stream)

    assert settling == [True, True]
    assert not any(f.imu_range_settling for f in parser.get_sensor_data().fingers)


def test_a_set_without_reply_stops_settling_after_the_timeout(monkeypatch):
    parser = UsbPacketParser()
    parser.create_set_imu_range_command(MAX_RANGE)
    later = protocol.time.monotonic() + protocol.REPLY_TIMEOUT_S + 0.1
    monkeypatch.setattr(protocol.time, "monotonic", lambda: later)

    parser.parse_sensor_packet(stream_packet(accelerometer(0, 0, 2048, 0)))

    assert not any(f.imu_range_settling for f in parser.get_sensor_data().fingers)
