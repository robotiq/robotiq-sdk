from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

REQUEST_STAYS = (
    "If an earlier motion ended incomplete, its request is still in force and the SDK keeps sending it: this "
    "refusal does not replace it, and the fingers may still move once the link returns, unless the gripper lost "
    "its power, in which case it comes back not activated and does nothing by itself."
)
HEALTH_HOLDS_THE_ADVICE = "gripper_get_health says what can be done about the fault."
RECOVERY_EFFECT = (
    "releases anything the gripper holds and moves the fingers through their full range, so the jaws should be "
    "cleared first if they can be"
)
SWEEP_WARNING = "the fingers will sweep their full range and the jaws must be empty and clear"
SAFETY_NOTICE = (
    "This is an industrial gripper, not a toy: its fingers can pinch and crush. Someone must stay at the "
    "gripper the whole time, with hands clear of the fingers and able to reach its 24 V supply at once. "
    "Interrupting the model does not stop a motion in progress, and this server has no stop command: to stop "
    "the gripper, cut its 24 V supply. Activating or recovering sweeps the fingers through their full range, "
    "so the jaws must be empty and clear. The Safety section of the README has the rest."
)
README_POINTER = "The Safety section of the README has the rest."
SAFETY_RULES = SAFETY_NOTICE.removesuffix(f" {README_POINTER}")
CLIENT_CANNOT_ASK = "the client cannot ask the user to confirm"
DO_NOT_CALL_AGAIN = "do not call it again"
Outcome = Literal["reached", "stopped_on_object", "incomplete", "refused"]
RecoveryOutcome = Literal["recovered", "incomplete", "refused"]
ActivationOutcome = Literal["activated", "incomplete", "refused"]


@dataclass(frozen=True)
class BackendState:
    opening_mm: float | None
    object_detected: bool | None
    detail: str = ""


@dataclass(frozen=True)
class BackendMotion:
    outcome: Outcome
    final_opening_mm: float | None
    detail: str = ""


@dataclass(frozen=True)
class BackendHealth:
    reachable: bool
    active: bool
    fault: str | None
    fault_needs_recover: bool
    detail: str = ""


@dataclass(frozen=True)
class BackendRecovery:
    outcome: RecoveryOutcome
    detail: str = ""


@dataclass(frozen=True)
class BackendActivation:
    outcome: ActivationOutcome
    detail: str = ""


@runtime_checkable
class GripperBackend(Protocol):
    name: str
    model: str

    def retire(self) -> bool: ...

    def opening_range_mm(self) -> tuple[float, float]: ...

    def speed_range_mm_s(self) -> tuple[float, float]: ...

    def read_state(self) -> BackendState: ...

    def move_to(self, opening_mm: float, effort: float, speed_mm_s: float, timeout_s: float) -> BackendMotion: ...

    def health(self) -> BackendHealth: ...

    def activate(self) -> BackendActivation: ...

    def recover(self) -> BackendRecovery: ...
