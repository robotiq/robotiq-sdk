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

def profile_names() -> list[str]:
    """
    The stable names of the shipped profiles, in the order of data/device_profiles.json: the names that profile_named takes.
    """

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

        Raises SerialIOException when the port cannot be opened, and DriverException when no gripper answers or connection_frequency is negative or NaN. While the link is down connection_state() is Faulted and get_health(gripper).reachable is false; the SDK keeps trying and resumes by itself when the gripper answers again. A port that has disappeared (the cable was unplugged) is not reopened: drop every reference to the gripper and construct a new one. Dropping the last reference waits for the exchange thread to stop with the GIL held, which takes up to one exchange period, and longer on a dead link.
        """

    def connection_state(self) -> ConnectionState: ...

def activate(gripper: Gripper, timeout: datetime.timedelta = ...) -> ActivationResult:
    """
    Make sure the gripper is activated and block until it reports completion. timeout is a datetime.timedelta.

    A gripper that is not active runs its calibration sweep, moving the fingers through their full range. Returns an ActivationResult; see Robotiq::activate in the C++ SDK for what each result means.
    """

def recover_from_fault(gripper: Gripper, timeout: datetime.timedelta = ...) -> ActivationResult:
    """
    Run the fault-recovery handshake, whether or not a fault is latched. Releases any grip and moves the fingers through their full range. Returns an ActivationResult, Activated or Timeout; see Robotiq::recoverFromFault in the C++ SDK. timeout is a datetime.timedelta.
    """

def make_fake_gripper(config: ConnectionConfig = ...) -> Gripper:
    """
    Create a gripper backed by an in-process simulated device, for tests and bring-up without hardware. Only the Modbus slave address and connection_frequency of config apply; the serial settings are ignored. Motion is instant, and there is no object detection and no fault injection. See Robotiq::makeFakeGripper in the C++ SDK for the frequency range and the errors.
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

    @property
    def has_major_fault(self) -> bool: ...

def move_to(gripper: Gripper, opening_metres: float, profile: DeviceProfile, *, speed: float, effort: float, timeout: datetime.timedelta = ...) -> MotionResult:
    """
    Move the fingers to an opening in metres and block until the motion ends.

    speed is in metres per second and effort is 0 to 1; both are required and keyword-only, and timeout is a datetime.timedelta. Returns a MotionResult. How the arguments convert, and what each outcome means, is documented on Robotiq::detail::moveTo in the C++ SDK.

    TimedOut means the call stopped waiting, not that the motion was cancelled: the request stays in force, so the fingers may still move afterwards. There is no stop call: send another command to replace it. After a TimedOut, read get_health and then get_state.

    Provisional: this function will change when the SDK's public control API is defined.
    """

def open(gripper: Gripper, profile: DeviceProfile, *, speed: float, effort: float, timeout: datetime.timedelta = ...) -> MotionResult:
    """
    Open the fingers fully and block until the motion ends. See move_to for the arguments and for what TimedOut means.

    Provisional: this function will change when the SDK's public control API is defined.
    """

def close(gripper: Gripper, profile: DeviceProfile, *, speed: float, effort: float, timeout: datetime.timedelta = ...) -> MotionResult:
    """
    Close the fingers fully and block until the motion ends. StoppedOnObject means the fingers stopped before the closed position, on a part or on anything else between them. See move_to for the arguments and for what TimedOut means.

    Provisional: this function will change when the SDK's public control API is defined.
    """

def get_state(gripper: Gripper, profile: DeviceProfile) -> State:
    """
    Read the opening in metres and the object detection from the latest status. Non-blocking.

    Only current while get_health(gripper).reachable is true. opening_metres is None when the profile cannot convert the position.

    Provisional: this function will change when the SDK's public control API is defined.
    """

def get_health(gripper: Gripper) -> Health:
    """
    Read the link, activation and fault state from the latest status. Non-blocking.

    See Robotiq::detail::getHealth in the C++ SDK for when the fields are stale and what needs_recover and has_major_fault cover: needs_recover reads the gripper's fault only, has_major_fault the controller's as well.

    Provisional: this function will change when the SDK's public control API is defined.
    """

def describe_faults(fault: FaultStatus) -> str | None:
    """
    Name the faults of a FaultStatus for a message to a person, such as "gripper fault ActionDelayed (0x05); controller fault EmergencyStop (0x0C)", or None when there is no fault to report. A communication gap (GripperFault.NoCommunication) is not reported, since it clears on its own; a controller fault always is. The wording is for people: do not parse it.

    Provisional: this function will change when the SDK's public control API is defined.
    """
