import threading
from collections.abc import Callable
from dataclasses import dataclass, replace

from fastmcp.client.elicitation import ElicitResult

from robotiq_mcp.backend import (
    BackendActivation,
    BackendHealth,
    BackendMotion,
    BackendRecovery,
    BackendState,
    GripperBackend,
)
from robotiq_mcp.confirmation import ANSWER
from robotiq_mcp.defaults import GRIPPER_NAME
from robotiq_mcp.service import GripperService

FINGERS = 2
YES = ElicitResult(action="accept", content={ANSWER: True})
HEALTHY = BackendHealth(reachable=True, active=True, fault=None, fault_needs_recover=False)
INACTIVE = BackendHealth(reachable=True, active=False, fault=None, fault_needs_recover=False)
LATCHED = BackendHealth(reachable=True, active=True, fault="gripper fault InternalFault", fault_needs_recover=True)
LATCHED_BUT_UNREACHABLE = BackendHealth(
    reachable=False, active=True, fault="gripper fault InternalFault", fault_needs_recover=True
)


def instant(_seconds: float) -> None:
    return None


async def says_yes(message, response_type, params, context):
    return YES


def service_of(gripper: GripperBackend, require_notice: bool = False) -> GripperService:
    return GripperService(lambda: {GRIPPER_NAME: gripper}, require_notice=require_notice)


@dataclass(frozen=True)
class MoveCall:
    opening_mm: float
    effort: float
    speed_mm_s: float
    timeout_s: float


class MockGripperBackend:
    name = "mock"
    model = "mock_2f_85"

    def __init__(
        self,
        object_width_mm: float | None = None,
        sleep_fn: Callable[[float], None] = instant,
        opening_range_mm: tuple[float, float] = (0.0, 85.0),
        speed_range_mm_s: tuple[float, float] = (20.0, 150.0),
        health: BackendHealth = HEALTHY,
    ) -> None:
        self._object_width_mm = object_width_mm
        self._sleep = sleep_fn
        self._opening_range_mm = opening_range_mm
        self._speed_range_mm_s = speed_range_mm_s
        self.current_health = health
        self.opening_mm = opening_range_mm[1]
        self.calls: list[MoveCall] = []
        self.recoveries = 0
        self.activations = 0
        self.next_motion: BackendMotion | None = None
        self.max_concurrent_moves = 0
        self.used = False
        self.retired = False
        self._running = 0
        self._guard = threading.Lock()

    def retire(self) -> bool:
        if self.used:
            return False
        self.retired = True
        return True

    def opening_range_mm(self) -> tuple[float, float]:
        return self._opening_range_mm

    def speed_range_mm_s(self) -> tuple[float, float]:
        return self._speed_range_mm_s

    def read_state(self) -> BackendState:
        self.used = True
        return BackendState(opening_mm=self.opening_mm, object_detected=False)

    def move_to(self, opening_mm: float, effort: float, speed_mm_s: float, timeout_s: float) -> BackendMotion:
        self.used = True
        refusal = self._refusal()
        if refusal is not None:
            return refusal
        self.calls.append(MoveCall(opening_mm, effort, speed_mm_s, timeout_s))
        with self._guard:
            self._running += 1
            self.max_concurrent_moves = max(self.max_concurrent_moves, self._running)
        try:
            return self.next_motion or self._travel(opening_mm, speed_mm_s, timeout_s)
        finally:
            with self._guard:
                self._running -= 1

    def health(self) -> BackendHealth:
        self.used = True
        return self.current_health

    def activate(self) -> BackendActivation:
        self.used = True
        self.activations += 1
        self.current_health = replace(self.current_health, active=True)
        return BackendActivation("activated")

    def recover(self) -> BackendRecovery:
        self.used = True
        self.recoveries += 1
        self.current_health = HEALTHY
        return BackendRecovery("recovered")

    def _refusal(self) -> BackendMotion | None:
        health = self.current_health
        if not health.reachable:
            return BackendMotion("refused", None, "The gripper is not reachable.")
        if health.fault_needs_recover:
            return BackendMotion("refused", None, "A major fault is latched.")
        if not health.active:
            return BackendMotion("refused", None, "The gripper is not activated.")
        return None

    def _travel(self, opening_mm: float, speed_mm_s: float, timeout_s: float) -> BackendMotion:
        stop_at, stalled = self._resolve_stop(opening_mm)
        duration_s = abs(stop_at - self.opening_mm) / (speed_mm_s * FINGERS)
        if duration_s > timeout_s:
            self._sleep(timeout_s)
            return BackendMotion("incomplete", self.opening_mm, "Did not finish within the timeout.")
        self._sleep(duration_s)
        self.opening_mm = stop_at
        return BackendMotion("stopped_on_object" if stalled else "reached", stop_at)

    def _resolve_stop(self, target_mm: float) -> tuple[float, bool]:
        width = self._object_width_mm
        if width is not None and target_mm < width < self.opening_mm:
            return width, True
        return target_mm, False
