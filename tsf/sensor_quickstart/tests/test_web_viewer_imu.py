import math
import sys
import types

import pytest

# CI installs only pytest: web_viewer needs websockets only to serve.
if "websockets" not in sys.modules:
    try:
        import websockets  # noqa: F401
    except ImportError:
        stub = types.ModuleType("websockets")
        stub.ConnectionClosed = Exception
        sys.modules["websockets"] = stub

import web_viewer
from protocol import NUM_FINGERS, ImuRange, SensorData

MAX_RANGE = ImuRange(3, 3)


def sample(imu_range, accel, gyro):
    data = SensorData()
    for finger in data.fingers:
        finger.imu_range = imu_range
        finger.accelerometer = list(accel)
        finger.gyroscope = list(gyro)
    return data


class FakeMonitor:
    imu_range_settable = True

    def __init__(self):
        self.requests = []

    def request_imu_range(self, imu_range):
        self.requests.append(imu_range)


def test_samples_are_scaled_with_their_own_range():
    buffer = web_viewer.SensorDataBuffer()

    buffer.push(sample(ImuRange(), [0, 16384, 0], [131, 0, 0]))
    buffer.push(sample(MAX_RANGE, [0, 2048, 0], [16, 0, 0]))

    assert [a[1] for a in buffer.accelerometer[0]] == [1.0, 1.0]
    assert [g[0] for g in buffer.gyroscope[0]] == [1.0, pytest.approx(16 / 16.4)]


def test_the_tip_estimate_survives_a_range_change(monkeypatch):
    clock = iter(i * 0.001 for i in range(10_000))
    monkeypatch.setattr(web_viewer.time, "perf_counter", lambda: next(clock))
    buffer = web_viewer.SensorDataBuffer()
    for _ in range(2 * web_viewer.TIP_CAL_SAMPLES):
        buffer.push(sample(ImuRange(), [0, -16384, 0], [0, 0, 0]))

    tilt = math.radians(20)
    tilted = [0, round(-2048 * math.cos(tilt)), round(2048 * math.sin(tilt))]
    for _ in range(1000):
        buffer.push(sample(MAX_RANGE, tilted, [0, 0, 0]))

    angles, valid = buffer.get_tip_snapshot()
    assert all(valid)
    assert [abs(a) for a in angles] == [pytest.approx(20, abs=0.5)] * NUM_FINGERS


def test_imu_samples_are_skipped_while_a_range_change_settles():
    buffer = web_viewer.SensorDataBuffer()
    data = sample(MAX_RANGE, [0, 2048, 0], [0, 0, 0])
    for finger in data.fingers:
        finger.imu_range_settling = True

    buffer.push(data)

    assert not buffer.accelerometer[0]


def test_the_imu_tab_reports_the_range_and_whether_it_can_change():
    viewer = web_viewer.WebViewer(FakeMonitor())
    viewer.buffer.push(sample(MAX_RANGE, [0, 0, 0], [0, 0, 0]))

    msg = viewer.tab_message("imu")

    assert msg["imuRange"] == [{"accelG": 16, "gyroDps": 2000}] * NUM_FINGERS
    assert msg["imuRangeSettable"]


def test_a_monitor_without_the_range_is_not_settable():
    viewer = web_viewer.WebViewer(object())

    assert not viewer.tab_message("imu")["imuRangeSettable"]


def test_the_browser_selects_a_range_in_g_and_dps():
    monitor = FakeMonitor()
    viewer = web_viewer.WebViewer(monitor)

    viewer.handle_message(None, {"type": "set_imu_range", "accel": 8, "gyro": 1000})

    assert monitor.requests == [ImuRange(2, 2)]


@pytest.mark.parametrize("accel, gyro", [(3, 250), (2, None), ("x", 250)])
def test_a_range_the_hub_does_not_have_is_ignored(accel, gyro):
    monitor = FakeMonitor()
    viewer = web_viewer.WebViewer(monitor)

    viewer.handle_message(None, {"type": "set_imu_range", "accel": accel, "gyro": gyro})

    assert monitor.requests == []
