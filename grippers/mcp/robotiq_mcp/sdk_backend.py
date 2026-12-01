import threading
from collections.abc import Callable

import robotiq_grippers as sdk
from robotiq_grippers import (
    DeviceProfile,
    Gripper,
    ObjectDetection,
)

from robotiq_mcp.backend import (
    BackendState,
)

MM_PER_M = 1000.0

DETECTIONS: dict[ObjectDetection, bool | None] = {
    ObjectDetection.DetectedWhileOpening: True,
    ObjectDetection.DetectedWhileClosing: True,
    ObjectDetection.AtRequestedPosition: False,
    ObjectDetection.Moving: None,
}

NOT_REACHABLE_STATE = "The gripper is not reachable: its link is down, so there is no fresh reading."
STATE_NOT_ACTIVE = (
    "The gripper is not activated, or its calibration is still running: its opening is not known until a "
    "motion has calibrated it."
)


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
