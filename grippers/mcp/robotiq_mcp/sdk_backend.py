import threading
from collections.abc import Callable

import robotiq_grippers as sdk
from robotiq_grippers import (
    ControllerFault,
    DeviceProfile,
    FaultSeverity,
    Gripper,
    GripperFault,
    ObjectDetection,
)

from robotiq_mcp.backend import (
    BackendHealth,
    BackendState,
)

MM_PER_M = 1000.0

DETECTIONS: dict[ObjectDetection, bool | None] = {
    ObjectDetection.DetectedWhileOpening: True,
    ObjectDetection.DetectedWhileClosing: True,
    ObjectDetection.AtRequestedPosition: False,
    ObjectDetection.Moving: None,
}
NOT_A_FAULT = {GripperFault.None_, GripperFault.NoCommunication}

NOT_REACHABLE_STATE = "The gripper is not reachable: its link is down, so there is no fresh reading."
CHECK_THE_CAUSE = (
    "With the user's agreement, gripper_recover can try to reset it; if the fault stays, ask the user to "
    "check its cause (emergency stop, 24 V supply, overcurrent)."
)
LINK_DOWN = (
    "The gripper is not reachable: its link is down, so the other fields are the last status received "
    "and may be stale. The SDK keeps trying and resumes by itself when the gripper answers again. If the "
    "cable was unplugged and plugged back in, reconnect this MCP server from the client's MCP settings "
    "(in Claude Code, run /mcp) or restart the client."
)
NOT_ACTIVE = (
    "The gripper is not activated, or its calibration is still running (the fingers may be moving): the "
    "next motion starts or waits for the calibration, which moves the fingers through their full range."
)
FAULT_LATCHED_HEALTH = "A major fault is latched ({fault}). " + CHECK_THE_CAUSE
STALE_FAULT = (
    "The last status received showed a major fault ({fault}), which may be stale. Motions and recoveries "
    "are refused until the link is back."
)
STATE_NOT_ACTIVE = (
    "The gripper is not activated, or its calibration is still running: its opening is not known until a "
    "motion has calibrated it."
)
FAULT_REPORTED = "The gripper reports {fault}."
ALL_WELL = "The gripper is reachable, active and reports no fault."


class SdkBackend:
    name: str = "sdk"

    def __init__(self, model: str, profile: DeviceProfile, connect: Callable[[], Gripper]) -> None:
        self.model = model
        self._profile = profile
        self._connect = connect
        self._gripper: Gripper | None = None
        self._connection_lock = threading.Lock()

    def opening_range_mm(self) -> tuple[float, float]:
        return self._profile.min_opening * MM_PER_M, self._profile.max_opening * MM_PER_M

    def speed_range_mm_s(self) -> tuple[float, float]:
        return self._profile.min_speed * MM_PER_M, self._profile.max_speed * MM_PER_M

    def read_state(self) -> BackendState:
        gripper = self._connected()
        return self._state_of(gripper, sdk.get_health(gripper))

    def health(self) -> BackendHealth:
        health = sdk.get_health(self._connected())
        fault = describe_fault(health.fault)
        latched = has_latched_major_fault(health)
        return BackendHealth(
            reachable=health.reachable,
            active=health.active,
            fault=fault,
            fault_needs_recover=latched,
            detail=describe_health(health, fault, latched),
        )

    def _state_of(self, gripper: Gripper, health: sdk.Health) -> BackendState:
        if not health.reachable:
            return BackendState(None, None, NOT_REACHABLE_STATE)
        if not health.active:
            return BackendState(None, None, STATE_NOT_ACTIVE)
        state = sdk.get_state(gripper, self._profile)
        return BackendState(to_mm(state.opening_metres), DETECTIONS[state.object_detection])

    def _connected(self) -> Gripper:
        with self._connection_lock:
            if self._gripper is None:
                self._gripper = self._connect()
            return self._gripper


def to_mm(metres: float | None) -> float | None:
    return None if metres is None else metres * MM_PER_M


def has_latched_major_fault(health: sdk.Health) -> bool:
    major_controller_fault = sdk.severity(health.fault.controller_fault()) == FaultSeverity.Major
    return health.needs_recover or major_controller_fault


def describe_fault(status: sdk.FaultStatus) -> str | None:
    faults = []
    if status.gripper_fault() not in NOT_A_FAULT:
        faults.append(f"gripper fault {status.gripper_fault().name}")
    if status.controller_fault() != ControllerFault.None_:
        faults.append(f"controller fault {status.controller_fault().name}")
    return "; ".join(faults) or None


def describe_health(health: sdk.Health, fault: str | None, latched: bool) -> str:
    notes = []
    if not health.reachable:
        notes.append(LINK_DOWN)
    elif not health.active and not latched:
        notes.append(NOT_ACTIVE)
    if latched and not health.reachable:
        notes.append(STALE_FAULT.format(fault=fault))
    elif latched:
        notes.append(FAULT_LATCHED_HEALTH.format(fault=fault))
    elif fault is not None:
        notes.append(FAULT_REPORTED.format(fault=fault))
    return " ".join(notes) or ALL_WELL
