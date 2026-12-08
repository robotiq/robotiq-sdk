import pytest

from robotiq_mcp import _core as rg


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
