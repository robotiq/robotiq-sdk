import math
import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from robotiq_mcp.backend import (
    CLIENT_CANNOT_ASK,
    DO_NOT_CALL_AGAIN,
    HEALTH_HOLDS_THE_ADVICE,
    REQUEST_STAYS,
    SAFETY_NOTICE,
    BackendActivation,
    BackendHealth,
    BackendMotion,
    BackendRecovery,
    GripperBackend,
)
from robotiq_mcp.defaults import (
    DEFAULT_EFFORT,
    MAX_EFFORT,
    MIN_EFFORT,
    MOTION_TIMEOUT_S,
)
from robotiq_mcp.errors import ConfigurationError, UnknownGripperError
from robotiq_mcp.models import (
    GripperActivationResult,
    GripperConfiguration,
    GripperHealth,
    GripperInfo,
    GripperMotionResult,
    GripperRecoveryResult,
    GripperState,
)

MM_DECIMALS = 2
DISPLAY_TOLERANCE = 1e-6
OBJECT_FLAGS = {"stopped_on_object": True, "reached": False}
NOT_REACHABLE = (
    "The gripper is not reachable, so it cannot be recovered. "
    f"{REQUEST_STAYS} Check the cable and the power, then read gripper_get_health."
)
ACTIVATION_NOT_REACHABLE = (
    "The gripper is not reachable, so it cannot be activated. "
    f"{REQUEST_STAYS} Check the cable and the power, then read gripper_get_health."
)
ACTIVATION_FAULT_LATCHED = (
    f"A major fault is latched and activating does not clear it, so nothing was done. {HEALTH_HOLDS_THE_ADVICE}"
)
NO_FAULT = (
    "No major fault is latched, so nothing was done: a recovery would release anything the gripper holds "
    "and move the fingers through their full range for no reason. "
    "Use gripper_open or gripper_close to move the fingers."
)


STOP_WHEN_THE_CLIENT_CANNOT_ASK = f"If gripper_activate was refused because {CLIENT_CANNOT_ASK}, {DO_NOT_CALL_AGAIN}."
NOTICE_NOT_CONFIRMED = (
    "Nothing was sent: the user has not confirmed the safety notice in this session. "
    f"Tell the user: {SAFETY_NOTICE} Then call gripper_activate: the user is asked to confirm it, and on "
    "a gripper that is already active nothing moves. Once the user has confirmed it, repeat the motion the user "
    f"asked for. {STOP_WHEN_THE_CLIENT_CANNOT_ASK}"
)
NOT_CONFIGURABLE = "This server cannot be configured from a conversation."
ALREADY_IN_USE = (
    "The gripper has already been used, so its model and port cannot change now: nothing was changed. Restart the "
    "server (reconnect it from the client's MCP settings, or restart the client) and configure it before its "
    "first use."
)


class GripperService:
    def __init__(
        self,
        find_backends: Callable[[], Mapping[str, GripperBackend]],
        configure: Callable[[str, str | None], GripperConfiguration] | None = None,
        require_notice: bool = True,
    ) -> None:
        self._find_backends = find_backends
        self._configure = configure
        self._require_notice = require_notice
        self._noticed: set[str] = set()
        self._backends: dict[str, GripperBackend] | None = None
        self._command_locks: dict[str, threading.Lock] = {}
        self._search_lock = threading.Lock()

    def configure(self, model: str, port: str | None) -> GripperConfiguration:
        if self._configure is None:
            raise ConfigurationError(NOT_CONFIGURABLE)
        with self._search_lock:
            if not all(backend.retire() for backend in (self._backends or {}).values()):
                raise ConfigurationError(ALREADY_IN_USE)
            self._backends = None
            return self._configure(model, port)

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
            if self._require_notice and gripper_name not in self._noticed:
                motion = BackendMotion("refused", None, NOTICE_NOT_CONFIRMED)
            else:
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

    def activate(self, gripper_name: str) -> GripperActivationResult:
        backend = self._backend(gripper_name)
        with self._command_locks[gripper_name]:
            self._noticed.add(gripper_name)
            obstacle = activation_obstacle(backend.health())
            activation = BackendActivation("refused", obstacle) if obstacle else backend.activate()
        return GripperActivationResult(
            gripper_name=gripper_name,
            outcome=activation.outcome,
            detail=activation.detail,
            backend=backend.name,
        )

    def recover(self, gripper_name: str) -> GripperRecoveryResult:
        backend = self._backend(gripper_name)
        with self._command_locks[gripper_name]:
            self._noticed.add(gripper_name)
            obstacle = recovery_obstacle(backend.health())
            recovery = BackendRecovery("refused", obstacle) if obstacle else backend.recover()
        return GripperRecoveryResult(
            gripper_name=gripper_name,
            outcome=recovery.outcome,
            detail=recovery.detail,
            backend=backend.name,
        )

    def why_not_activate(self, gripper_name: str) -> str | None:
        backend = self._backend(gripper_name)
        with self._command_locks[gripper_name]:
            return activation_obstacle(backend.health())

    def why_not_recover(self, gripper_name: str) -> str | None:
        backend = self._backend(gripper_name)
        with self._command_locks[gripper_name]:
            return recovery_obstacle(backend.health())

    def refuse_activation(self, gripper_name: str, detail: str) -> GripperActivationResult:
        return GripperActivationResult(
            gripper_name=gripper_name, outcome="refused", detail=detail, backend=self._backend(gripper_name).name
        )

    def refuse_recovery(self, gripper_name: str, detail: str) -> GripperRecoveryResult:
        return GripperRecoveryResult(
            gripper_name=gripper_name, outcome="refused", detail=detail, backend=self._backend(gripper_name).name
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


def activation_obstacle(health: BackendHealth) -> str | None:
    if not health.reachable:
        return ACTIVATION_NOT_REACHABLE
    if health.fault_needs_recover:
        return ACTIVATION_FAULT_LATCHED
    return None


def recovery_obstacle(health: BackendHealth) -> str | None:
    if not health.reachable:
        return NOT_REACHABLE
    if not health.fault_needs_recover:
        return NO_FAULT
    return None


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
