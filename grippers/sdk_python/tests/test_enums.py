import pytest

import robotiq_grippers as rg

VALUES = {
    "ActivationResult": {"Activated": 0, "AlreadyActive": 1, "FaultLatched": 2, "Timeout": 3},
    "ConnectionState": {"Disconnected": 0, "Connecting": 1, "Operational": 2, "Faulted": 3},
    "MotionOutcome": {"Reached": 0, "StoppedOnObject": 1, "TimedOut": 2, "NotSent": 3},
    "ActivationState": {"Reset": 0, "InProgress": 1, "Reserved": 2, "Complete": 3},
    "ObjectDetection": {"Moving": 0, "DetectedWhileOpening": 1, "DetectedWhileClosing": 2, "AtRequestedPosition": 3},
    "FaultSeverity": {"None_": 0, "Warning": 1, "Minor": 2, "Major": 3},
    "GripperFault": {
        "None_": 0x00,
        "BrakeProblem": 0x03,
        "BlockedAtStart": 0x04,
        "ActionDelayed": 0x05,
        "ActivationRequired": 0x07,
        "OverTemperature": 0x08,
        "NoCommunication": 0x09,
        "UnderVoltage": 0x0A,
        "AutomaticReleaseInProgress": 0x0B,
        "InternalFault": 0x0C,
        "ActivationFault": 0x0D,
        "Overcurrent": 0x0E,
        "AutomaticReleaseComplete": 0x0F,
    },
    "ControllerFault": {
        "None_": 0x00,
        "Supply24VNotDetected": 0x04,
        "NoDeviceDetected": 0x05,
        "CommunicationNotReady": 0x09,
        "EmergencyStop": 0x0C,
        "Overcurrent": 0x0E,
    },
}


@pytest.mark.parametrize("name", VALUES)
def test_every_member_has_the_value_the_header_gives_it(name):
    members = {member.name: member.value for member in getattr(rg, name)}
    unlisted = {key for key in members if key not in VALUES[name]}
    assert all(key.startswith("Reserved") for key in unlisted)
    assert {key: value for key, value in members.items() if key in VALUES[name]} == VALUES[name]


@pytest.mark.parametrize("name", ["GripperFault", "ControllerFault"])
def test_a_reserved_member_carries_the_number_in_its_name(name):
    reserved = {member.name: member.value for member in getattr(rg, name) if member.name.startswith("Reserved")}
    assert reserved
    assert all(value == int(key.removeprefix("Reserved")) for key, value in reserved.items())


@pytest.mark.parametrize("name", ["GripperFault", "ControllerFault"])
def test_every_fault_code_has_a_member_so_reading_a_fault_never_raises(name):
    assert {member.value for member in getattr(rg, name)} == set(range(16))


def test_fault_severity_is_exposed_for_both_fault_kinds():
    assert rg.severity(rg.GripperFault.None_) == rg.FaultSeverity.None_
    assert rg.severity(rg.GripperFault.ActionDelayed) == rg.FaultSeverity.Warning
    assert rg.severity(rg.GripperFault.OverTemperature) == rg.FaultSeverity.Minor
    assert rg.severity(rg.GripperFault.InternalFault) == rg.FaultSeverity.Major
    assert rg.severity(rg.ControllerFault.NoDeviceDetected) == rg.FaultSeverity.Warning
    assert rg.severity(rg.ControllerFault.CommunicationNotReady) == rg.FaultSeverity.Minor
    assert rg.severity(rg.ControllerFault.EmergencyStop) == rg.FaultSeverity.Major


def test_a_code_the_manual_leaves_undefined_is_a_major_fault():
    assert rg.severity(rg.GripperFault.Reserved1) == rg.FaultSeverity.Major
    assert rg.severity(rg.ControllerFault.Reserved1) == rg.FaultSeverity.Major
