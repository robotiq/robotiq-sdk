import math
import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from robotiq_mcp.backend import GripperBackend
from robotiq_mcp.config import (
    DEFAULT_EFFORT,
    MAX_EFFORT,
    MIN_EFFORT,
    MOTION_TIMEOUT_S,
)
from robotiq_mcp.errors import UnknownGripperError
from robotiq_mcp.models import (
    GripperHealth,
    GripperInfo,
    GripperMotionResult,
    GripperState,
)

MM_DECIMALS = 2
DISPLAY_TOLERANCE = 1e-6
OBJECT_FLAGS = {"stopped_on_object": True, "reached": False}


class GripperService:
    def __init__(self, find_backends: Callable[[], Mapping[str, GripperBackend]]) -> None:
        self._find_backends = find_backends
        self._backends: dict[str, GripperBackend] | None = None
        self._command_locks: dict[str, threading.Lock] = {}
        self._search_lock = threading.Lock()

    def list_grippers(self) -> list[GripperInfo]:
        infos = []
        for name, backend in self._known().items():
            slowest_mm_s, fastest_mm_s = backend.speed_range_mm_s()
            infos.append(
                GripperInfo(
                    gripper_name=name,
                    model=backend.model,
                    backend=backend.name,
                    max_opening_mm=backend.opening_range_mm()[1],
                    min_speed_mm_s=slowest_mm_s,
                    max_speed_mm_s=fastest_mm_s,
                )
            )
        return infos

    def require_known(self, gripper_name: str) -> None:
        self._backend(gripper_name)

    def get_state(self, gripper_name: str) -> GripperState:
        backend = self._backend(gripper_name)
        state = backend.read_state()
        return GripperState(
            gripper_name=gripper_name,
            opening_mm=round_mm(state.opening_mm),
            object_detected=state.object_detected,
            detail=state.detail,
            backend=backend.name,
            measured_at=datetime.now(UTC),
        )

    def open_fully(
        self,
        gripper_name: str,
        effort: float | None = None,
        speed_mm_s: float | None = None,
    ) -> GripperMotionResult:
        widest_mm = self._backend(gripper_name).opening_range_mm()[1]
        return self.move_to_opening(gripper_name, widest_mm, effort, speed_mm_s)

    def close_fully(
        self,
        gripper_name: str,
        effort: float | None = None,
        speed_mm_s: float | None = None,
    ) -> GripperMotionResult:
        narrowest_mm = self._backend(gripper_name).opening_range_mm()[0]
        return self.move_to_opening(gripper_name, narrowest_mm, effort, speed_mm_s)

    def move_to_opening(
        self,
        gripper_name: str,
        opening_mm: float,
        effort: float | None = None,
        speed_mm_s: float | None = None,
    ) -> GripperMotionResult:
        require_finite(opening_mm=opening_mm, effort=effort, speed_mm_s=speed_mm_s)
        backend = self._backend(gripper_name)
        narrowest_mm, widest_mm = backend.opening_range_mm()
        slowest_mm_s, fastest_mm_s = backend.speed_range_mm_s()
        target_mm = clamp(opening_mm, narrowest_mm, widest_mm)
        applied_effort = clamp(DEFAULT_EFFORT if effort is None else effort, MIN_EFFORT, MAX_EFFORT)
        applied_speed = clamp(fastest_mm_s if speed_mm_s is None else speed_mm_s, slowest_mm_s, fastest_mm_s)
        with self._command_locks[gripper_name]:
            motion = backend.move_to(target_mm, applied_effort, applied_speed, MOTION_TIMEOUT_S)
        return GripperMotionResult(
            gripper_name=gripper_name,
            commanded_opening_mm=round(target_mm, MM_DECIMALS),
            achieved_opening_mm=round_mm(motion.final_opening_mm),
            object_detected=OBJECT_FLAGS.get(motion.outcome),
            outcome=motion.outcome,
            detail=describe_limits(opening_mm, target_mm, effort, applied_effort, speed_mm_s, applied_speed)
            + motion.detail,
            backend=backend.name,
        )

    def get_health(self, gripper_name: str) -> GripperHealth:
        backend = self._backend(gripper_name)
        health = backend.health()
        return GripperHealth(
            gripper_name=gripper_name,
            reachable=health.reachable,
            active=health.active,
            fault=health.fault,
            fault_needs_recover=health.fault_needs_recover,
            detail=health.detail,
            backend=backend.name,
        )

    def _known(self) -> dict[str, GripperBackend]:
        with self._search_lock:
            if self._backends is None:
                backends = dict(self._find_backends())
                self._command_locks = {name: threading.Lock() for name in backends}
                self._backends = backends
            return self._backends

    def _backend(self, gripper_name: str) -> GripperBackend:
        known = self._known()
        if gripper_name not in known:
            available = ", ".join(known) or "(none)"
            raise UnknownGripperError(f"Unknown gripper '{gripper_name}'. Available: {available}")
        return known[gripper_name]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def round_mm(value: float | None) -> float | None:
    return None if value is None else round(value, MM_DECIMALS)


def require_finite(**values: float | None) -> None:
    for name, value in values.items():
        if value is not None and not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number, got {value}.")


def differs(requested: float, applied: float) -> bool:
    return not math.isclose(requested, applied, rel_tol=0.0, abs_tol=DISPLAY_TOLERANCE)


def describe_limits(
    opening_mm: float,
    target_mm: float,
    effort: float | None,
    applied_effort: float,
    speed_mm_s: float | None,
    applied_speed: float,
) -> str:
    notes = []
    if differs(opening_mm, target_mm):
        notes.append(f"Requested {opening_mm:g} mm, clamped to {target_mm:g} mm.")
    if effort is not None and differs(effort, applied_effort):
        notes.append(f"Requested effort {effort:g}, clamped to {applied_effort:g}.")
    if speed_mm_s is not None and differs(speed_mm_s, applied_speed):
        notes.append(f"Requested speed {speed_mm_s:g} mm/s, clamped to {applied_speed:g} mm/s.")
    return "".join(f"{note} " for note in notes)
