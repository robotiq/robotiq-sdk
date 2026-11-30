import datetime
import enum
from typing import overload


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

class MotionOutcome(enum.Enum):
    Reached = 0

    StoppedOnObject = 1

    TimedOut = 2

    NotSent = 3

class GripperFault(enum.Enum):
    None_ = 0

    Reserved1 = 1

    Reserved2 = 2

    Reserved6 = 6

    BrakeProblem = 3

    BlockedAtStart = 4

    ActionDelayed = 5

    ActivationRequired = 7

    OverTemperature = 8

    NoCommunication = 9

    UnderVoltage = 10

    AutomaticReleaseInProgress = 11

    InternalFault = 12

    ActivationFault = 13

    Overcurrent = 14

    AutomaticReleaseComplete = 15

class ControllerFault(enum.Enum):
    None_ = 0

    Reserved1 = 1

    Reserved2 = 2

    Reserved3 = 3

    Reserved6 = 6

    Reserved7 = 7

    Reserved8 = 8

    Reserved10 = 10

    Reserved11 = 11

    Reserved13 = 13

    Reserved15 = 15

    Supply24VNotDetected = 4

    NoDeviceDetected = 5

    CommunicationNotReady = 9

    EmergencyStop = 12

    Overcurrent = 14

class FaultSeverity(enum.Enum):
    None_ = 0

    Warning = 1

    Minor = 2

    Major = 3

@overload
def severity(fault: GripperFault) -> FaultSeverity: ...

@overload
def severity(fault: ControllerFault) -> FaultSeverity: ...

class FaultStatus:
    def gripper_fault(self) -> GripperFault: ...

    def controller_fault(self) -> ControllerFault: ...

    def raw(self) -> int: ...

class ActivationState(enum.Enum):
    Reset = 0

    InProgress = 1

    Reserved = 2

    Complete = 3

class ObjectDetection(enum.Enum):
    Moving = 0

    DetectedWhileOpening = 1

    DetectedWhileClosing = 2

    AtRequestedPosition = 3

class GripperStatusFlags:
    def activated(self) -> bool: ...

    def go_to_enabled(self) -> bool: ...

    def activation_state(self) -> ActivationState: ...

    def object_detection(self) -> ObjectDetection: ...

    def raw(self) -> int: ...

class GripperStatus:
    @property
    def gripper_status(self) -> GripperStatusFlags: ...

    @property
    def fault_status(self) -> FaultStatus: ...

    @property
    def position_request_echo(self) -> int: ...

    @property
    def position(self) -> int: ...

    @property
    def current(self) -> int: ...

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

class MotionResult:
    @property
    def outcome(self) -> MotionOutcome: ...

    @property
    def final_status(self) -> GripperStatus: ...

class State:
    @property
    def opening_metres(self) -> float | None: ...

    @property
    def object_detection(self) -> ObjectDetection: ...

class Health:
    @property
    def reachable(self) -> bool: ...

    @property
    def active(self) -> bool: ...

    @property
    def fault(self) -> FaultStatus: ...

    @property
    def needs_recover(self) -> bool: ...

def move_to(gripper: Gripper, opening_metres: float, profile: DeviceProfile, *, speed: float, effort: float, timeout: datetime.timedelta = ...) -> MotionResult:
    """
    Move the fingers to an opening in metres and block until the motion ends.

    speed is in metres per second and effort is 0 to 1; both are required and keyword-only, and timeout is a datetime.timedelta.

    The gripper must be activated first: one that is not does not move, and the call reports TimedOut after the timeout. An opening outside the profile's range is clamped to the nearest end and still reports Reached. A speed outside the profile's range is brought to the nearest end (a speed of zero becomes the slowest speed, not a stop) and an effort above 1 saturates; an effort of 0 is the gripper's minimum force, not none. NotSent means nothing was sent because the opening, speed or effort is NaN, infinite, or a negative speed or effort. A timeout of zero or less does not stop the request being sent: the call returns TimedOut at once and the fingers move. Asking again for the opening the fingers already hold starts no motion and ignores a new speed or effort.

    TimedOut means the call stopped waiting, not that the motion was cancelled: the request stays in force, so the fingers may still move afterwards, for example when a lost link comes back. Send another command to replace it; there is no stop call. After a TimedOut, read get_health and then get_state.

    The caller must be the gripper's only commander for the whole call. The GIL is released, so two threads must not command one gripper at once.
    """

def open(gripper: Gripper, profile: DeviceProfile, *, speed: float, effort: float, timeout: datetime.timedelta = ...) -> MotionResult:
    """
    Open the fingers fully and block until the motion ends. See move_to for the arguments and for what TimedOut means.
    """

def close(gripper: Gripper, profile: DeviceProfile, *, speed: float, effort: float, timeout: datetime.timedelta = ...) -> MotionResult:
    """
    Close the fingers fully and block until the motion ends. StoppedOnObject means the fingers stopped before the closed position, on a part or on anything else between them. See move_to for the arguments and for what TimedOut means.
    """

def get_state(gripper: Gripper, profile: DeviceProfile) -> State:
    """
    Read the opening in metres and the object detection from the latest status. Returns at once and never touches the bus.

    Only valid while get_health(gripper).reachable is true: after a dropped link it keeps returning the last values. opening_metres is None when the profile cannot convert the position.
    """

def get_health(gripper: Gripper) -> Health:
    """
    Read the link, activation and fault state from the latest status. Returns at once and never touches the bus.

    When reachable is false every other field is the last status received and may be stale. needs_recover is true only for a major gripper fault, which only recover_from_fault clears; it does not cover controller faults, so also check severity(health.fault.controller_fault()).
    """
