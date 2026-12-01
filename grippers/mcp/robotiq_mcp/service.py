import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from robotiq_mcp.backend import GripperBackend
from robotiq_mcp.errors import UnknownGripperError
from robotiq_mcp.models import (
    GripperHealth,
    GripperInfo,
    GripperState,
)

MM_DECIMALS = 2


class GripperService:
    def __init__(self, find_backends: Callable[[], Mapping[str, GripperBackend]]) -> None:
        self._find_backends = find_backends
        self._backends: dict[str, GripperBackend] | None = None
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
                self._backends = backends
            return self._backends

    def _backend(self, gripper_name: str) -> GripperBackend:
        known = self._known()
        if gripper_name not in known:
            available = ", ".join(known) or "(none)"
            raise UnknownGripperError(f"Unknown gripper '{gripper_name}'. Available: {available}")
        return known[gripper_name]


def round_mm(value: float | None) -> float | None:
    return None if value is None else round(value, MM_DECIMALS)
