import datetime
import enum


class GripperError(Exception):
    pass

class DriverException(GripperError):
    pass

class SerialIOException(GripperError):
    pass

class ActivationResult(enum.Enum):
    Activated = 0

    AlreadyActive = 1

    FaultLatched = 2

    Timeout = 3

class ConnectionState(enum.Enum):
    Disconnected = 0

    Connecting = 1

    Operational = 2

    Faulted = 3

class SerialConfig:
    def __init__(self) -> None: ...

    @property
    def port(self) -> str: ...

    @port.setter
    def port(self, arg: str, /) -> None: ...

    @property
    def baudrate(self) -> int: ...

    @baudrate.setter
    def baudrate(self, arg: int, /) -> None: ...

    @property
    def timeout(self) -> datetime.timedelta: ...

    @timeout.setter
    def timeout(self, arg: datetime.timedelta, /) -> None: ...

    @property
    def latency_timer_ms(self) -> int: ...

    @latency_timer_ms.setter
    def latency_timer_ms(self, arg: int, /) -> None: ...

class ConnectionConfig:
    def __init__(self) -> None: ...

    @property
    def serial(self) -> SerialConfig: ...

    @serial.setter
    def serial(self, arg: SerialConfig, /) -> None: ...

    @property
    def modbus_slave_address(self) -> int: ...

    @modbus_slave_address.setter
    def modbus_slave_address(self, arg: int, /) -> None: ...

    @property
    def connection_frequency(self) -> float: ...

    @connection_frequency.setter
    def connection_frequency(self, arg: float, /) -> None: ...

class DeviceProfile:
    @property
    def min_speed(self) -> float: ...

    @property
    def max_speed(self) -> float: ...

    @property
    def min_opening(self) -> float: ...

    @property
    def max_opening(self) -> float: ...

    @property
    def open_position(self) -> int: ...

    @property
    def closed_position(self) -> int: ...

    @property
    def knuckle_angle_per_count(self) -> float: ...

    def register_position_range(self) -> float: ...

    def opening_range(self) -> float: ...

    def has_knuckle(self) -> bool: ...

    def knuckle_angle_range(self) -> float: ...

def profile_named(name: str) -> DeviceProfile | None: ...

class Gripper:
    def __init__(self, config: ConnectionConfig) -> None:
        """
        Connect to the gripper on the serial port named in config. Blocks while connecting.

        Raises SerialIOException when the port cannot be opened, and DriverException when no gripper answers or connection_frequency is negative or NaN. While the link is down connection_state() is Faulted and get_health(gripper).reachable is false; the SDK keeps trying and resumes by itself when the gripper answers again. A port that has disappeared (the cable was unplugged) is not reopened: drop every reference to the gripper and construct a new one. Dropping the last reference waits for the exchange thread to stop with the GIL held, which takes about one exchange period, and longer on a dead link.
        """

    def connection_state(self) -> ConnectionState: ...

def activate(gripper: Gripper, timeout: datetime.timedelta = ...) -> ActivationResult:
    """
    Make sure the gripper is activated and block until it reports completion. timeout is a datetime.timedelta.

    A gripper that is not active runs its calibration sweep, moving the fingers through their full range; one that is already active is left alone. Returns FaultLatched without acting when a major fault is latched; only recover_from_fault clears one. Returns Timeout when completion did not arrive in time, which includes a link that is down. The caller must be the gripper's only commander for the whole call.
    """

def recover_from_fault(gripper: Gripper, timeout: datetime.timedelta = ...) -> ActivationResult:
    """
    Run the fault-recovery handshake, whether or not a fault is latched. Releases any grip and moves the fingers through their full range. Returns Activated, or Timeout when completion did not arrive in time. timeout is a datetime.timedelta. The caller must be the gripper's only commander for the whole call.
    """

def make_fake_gripper(config: ConnectionConfig = ...) -> Gripper:
    """
    Create a gripper backed by an in-process simulated device, for tests and bring-up without hardware. Only the Modbus slave address and connection_frequency of config apply (the frequency is limited to 0.1 to 1000 Hz); the serial settings are ignored. Motion is instant, and there is no object detection and no fault injection.
    """
