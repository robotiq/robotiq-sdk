"""Serial number of the gripper, holding registers 510 to 513."""

from types import SimpleNamespace

import pytest

from gripper_control import decode_serial_number, read_serial_number


def test_serial_number_reads_as_on_the_label():
    # the number is 1 * 65536 + 4464
    assert decode_serial_number([0x4300, 0x0000, 0x1170, 0x0001]) == "C-70000"
    assert decode_serial_number([0x4142, 0x4300, 0x002A, 0x0000]) == "ABC-00042"


@pytest.mark.parametrize("registers", [[0] * 4, [0xFFFF] * 4, [0x4300, 0, 0, 0], [0x4300]],
                         ids=["zeros", "erased", "no number", "short"])
def test_no_serial_number(registers):
    assert decode_serial_number(registers) == ""


def _gripper(read):
    return SimpleNamespace(device_id=9, _client=SimpleNamespace(read_holding_registers=read))


def test_read_serial_number():
    def read(address, count, device_id):
        assert (address, count, device_id) == (510, 4, 9)
        return SimpleNamespace(isError=lambda: False, registers=[0x4300, 0x0000, 0x1170, 0x0001])
    assert read_serial_number(_gripper(read)) == "C-70000"


def test_a_gripper_that_does_not_answer_has_no_serial():
    def read(**kwargs):
        raise OSError("no reply")
    assert read_serial_number(_gripper(read)) == ""
    assert read_serial_number(_gripper(lambda **k: SimpleNamespace(isError=lambda: True))) == ""
