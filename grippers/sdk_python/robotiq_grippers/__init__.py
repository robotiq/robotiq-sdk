"""Python bindings of the Robotiq grippers SDK.

Provisional: the package covers what the Robotiq MCP server needs, its control functions bind the SDK's internal
Robotiq::detail ones, and any name may change in any release.

A gripper has one commander: only one thread at a time may call move_to, open, close, activate or
recover_from_fault on the same Gripper. Any thread may call get_state, get_health and connection_state at any
time. A Gripper must not be used in a process forked after it was created.
"""

from ._core import (
    ActivationResult,
    ActivationState,
    ConnectionConfig,
    ConnectionState,
    ControllerFault,
    DeviceProfile,
    DriverException,
    FaultSeverity,
    FaultStatus,
    Gripper,
    GripperError,
    GripperFault,
    GripperStatus,
    GripperStatusFlags,
    Health,
    MotionOutcome,
    MotionResult,
    ObjectDetection,
    SerialConfig,
    SerialIOException,
    State,
    activate,
    close as close,
    describe_faults,
    get_health,
    get_state,
    make_fake_gripper,
    move_to,
    open as open,
    profile_named,
    profile_names,
    recover_from_fault,
    severity,
)

# open and close stay out of __all__ so that a star import does not shadow the builtin open.
__all__ = [
    "ActivationResult",
    "ActivationState",
    "ConnectionConfig",
    "ConnectionState",
    "ControllerFault",
    "DeviceProfile",
    "DriverException",
    "FaultSeverity",
    "FaultStatus",
    "Gripper",
    "GripperError",
    "GripperFault",
    "GripperStatus",
    "GripperStatusFlags",
    "Health",
    "MotionOutcome",
    "MotionResult",
    "ObjectDetection",
    "SerialConfig",
    "SerialIOException",
    "State",
    "activate",
    "describe_faults",
    "get_health",
    "get_state",
    "make_fake_gripper",
    "move_to",
    "profile_named",
    "profile_names",
    "recover_from_fault",
    "severity",
]
