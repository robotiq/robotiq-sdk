"""Serial number of the gripper, read by pyrobotiqgripper's probe."""

import sys
from types import SimpleNamespace

import pytest

import gripper_control
from gripper_control import label_serial, open_gripper


@pytest.mark.parametrize("text", ["C-70000", "ABC-00042", "ABCD-12345678"])
def test_serial_as_on_the_label(text):
    assert label_serial(text) == text


# "abc-1684348960": a bench 2F-85 whose registers 510 to 513 hold text ("def ")
@pytest.mark.parametrize("text", [None, "", "abc-1684348960", "C-1684348960", "ABCDE-12345", "C-123", "C-00042 "],
                         ids=["none", "empty", "text in the registers", "number too long", "5 letters",
                              "number too short", "trailing space"])
def test_not_a_label_is_not_reported(text):
    assert label_serial(text) == ""


@pytest.fixture
def rq(monkeypatch):
    """A stand-in for pyrobotiqgripper: records what find_gripper is asked."""
    calls = []
    found = SimpleNamespace(port="COM7", device_id=9, serial_number="C-70000")

    def find_gripper(**kwargs):
        calls.append(kwargs)
        return found

    def gripper(com_port, device_id):
        return SimpleNamespace(com_port=com_port, device_id=device_id)

    fake = SimpleNamespace(find_gripper=find_gripper, RobotiqGripper=gripper, calls=calls, found=found)
    monkeypatch.setitem(sys.modules, "pyrobotiqgripper", fake)
    return fake


def test_open_gripper_takes_the_serial_from_the_probe(rq, monkeypatch):
    monkeypatch.setattr(gripper_control, "usb_serial_ports", lambda skip: ["COM7", "COM9"])
    gripper, port, serial = open_gripper(skip_ports=["COM3"])
    assert (port, serial) == ("COM7", "C-70000")
    assert (gripper.com_port, gripper.device_id) == ("COM7", 9)
    assert rq.calls == [{"candidate_ports": ["COM7", "COM9"], "skip_ports": ["COM3"]}]


def test_open_gripper_probes_only_the_port_given(rq):
    open_gripper("COM7", skip_ports=["COM3"])
    assert rq.calls == [{"candidate_ports": ["COM7"]}]


def test_a_serial_that_is_not_a_label_is_dropped(rq):
    rq.found.serial_number = "abc-1684348960"
    assert open_gripper("COM7")[2] == ""
    rq.found.serial_number = None       # the probe could not read it
    assert open_gripper("COM7")[2] == ""


def test_skipped_ports_are_never_candidates(monkeypatch):
    from serial.tools import list_ports
    ports = [SimpleNamespace(device=d, vid=1) for d in ("COM3", "COM7")]
    monkeypatch.setattr(list_ports, "comports", lambda: ports)
    assert gripper_control.usb_serial_ports(["COM3"]) == ["COM7"]
