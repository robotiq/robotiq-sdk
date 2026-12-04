import threading
from collections.abc import Callable
from datetime import timedelta

import robotiq_grippers as sdk
from robotiq_grippers import (
    ActivationResult,
    DeviceProfile,
    Gripper,
    GripperFault,
    MotionOutcome,
    ObjectDetection,
)

from robotiq_mcp.backend import (
    HEALTH_HOLDS_THE_ADVICE,
    REQUEST_STAYS,
    BackendActivation,
    BackendHealth,
    BackendMotion,
    BackendRecovery,
    BackendState,
    Outcome,
)
from robotiq_mcp.defaults import REAL_BACKEND, SIMULATED_BACKEND
from robotiq_mcp.errors import ConfigurationError

MM_PER_M = 1000.0

OUTCOMES: dict[MotionOutcome, Outcome] = {
    MotionOutcome.Reached: "reached",
    MotionOutcome.StoppedOnObject: "stopped_on_object",
    MotionOutcome.TimedOut: "incomplete",
    MotionOutcome.NotSent: "refused",
}
DETECTIONS: dict[ObjectDetection, bool | None] = {
    ObjectDetection.DetectedWhileOpening: True,
    ObjectDetection.DetectedWhileClosing: True,
    ObjectDetection.AtRequestedPosition: False,
    ObjectDetection.Moving: None,
}

RETIRED = "The gripper's model or port was changed while this call was starting, so nothing was sent. Repeat the call."
REACHED = "The fingers reached the commanded opening."
STOPPED = (
    "The fingers stopped before the commanded opening: the gripper detected something in their way. Asking "
    "again for the opening you last requested changes nothing, whatever the effort: to raise the grip, request "
    "an opening more than 1 mm narrower than achieved_opening_mm; to lower it, open fully with a high effort, "
    "then close again with the lower effort."
)
TIMED_OUT = (
    "The call stopped waiting after {timeout:g} s but the motion was not cancelled: the request stays in "
    "force and the fingers may still move later while the gripper stays active. There is no "
    "stop command; another motion replaces it. Read gripper_get_health, then gripper_get_state, before acting."
)
NOT_SENT = "Nothing was sent: the SDK could not convert the request for this gripper's profile."
DETAILS: dict[MotionOutcome, str] = {
    MotionOutcome.Reached: REACHED,
    MotionOutcome.StoppedOnObject: STOPPED,
    MotionOutcome.TimedOut: TIMED_OUT,
    MotionOutcome.NotSent: NOT_SENT,
}
NOT_REACHABLE_STATE = "The gripper is not reachable: its link is down, so there is no fresh reading."
NOT_REACHABLE_MOTION = (
    f"Nothing was sent: the gripper is not reachable (its link is down). {REQUEST_STAYS} Read gripper_get_health."
)
CAUSES = "(emergency stop, 24 V supply, overcurrent)"
CHECK_THE_CAUSE = (
    "Tell the user: they can ask for a recovery or power-cycle the gripper, and if the fault stays, check its "
    f"cause {CAUSES}. Do not start a recovery yourself."
)
CHECK_THE_CONTROLLER_CAUSE = (
    "A controller fault such as an emergency stop may clear by itself once its cause is gone: tell the user to "
    "remove the cause (release the emergency stop, check the 24 V supply), then read gripper_get_health again. "
    "If the fault is still reported, they can ask for a recovery, which releases anything the gripper holds "
    "and sweeps the fingers, so never while the cause remains. Do not start it yourself."
)
CHECK_THE_CAUSE_UNASKED = (
    "This server allows a recovery without being asked: tell the user, then call gripper_recover once. It "
    "releases anything the gripper holds and sweeps the fingers. If the fault stays, tell the user to check its "
    f"cause {CAUSES} or to power-cycle the gripper."
)
FAULT_LATCHED_MOTION = "Nothing was sent: a major fault is latched ({fault}). {advice}"
ASK_FOR_THE_ACTIVATION = (
    "when the calibration is not running, tell the user they can ask for the activation once the jaws are empty "
    "and clear. Do not start it yourself."
)
CALL_THE_ACTIVATION = "when the calibration is not running, call gripper_activate."
NOT_ACTIVE_MOTION = (
    "Nothing was sent: the gripper is not activated, or its calibration is still running. Activating it moves "
    f"the fingers through their full range: read gripper_get_health, and {ASK_FOR_THE_ACTIVATION}"
)
NOT_ACTIVE_MOTION_SIMULATED = (
    "Nothing was sent: the gripper is not activated, or its calibration is still running. Read "
    f"gripper_get_health, and {CALL_THE_ACTIVATION}"
)
ACTIVATED = "The gripper is activated: it calibrated itself by moving the fingers through their full range."
ALREADY_ACTIVE = "The gripper was already active: nothing was done and the fingers did not move."
ACTIVATION_FAULT = (
    f"Nothing was done: the gripper refused to activate because a major fault is latched. {HEALTH_HOLDS_THE_ADVICE}"
)
ACTIVATION_TIMEOUT = (
    "The gripper did not finish activating in time. Its calibration sweep through the full range may have run "
    "and may still run, and an earlier request may still be in force. "
    "Read gripper_get_health, then gripper_get_state, before acting."
)
LINK_DOWN = (
    "The gripper is not reachable: its link is down, so the other fields are the last status received "
    "and may be stale. The SDK keeps trying and resumes by itself when the gripper answers again. If the "
    "cable was unplugged and plugged back in, reconnect this MCP server from the client's MCP settings "
    "(in Claude Code, run /mcp) or restart the client."
)
NOT_ACTIVE = (
    "The gripper is not activated, or its calibration is still running (the fingers may be moving). Motions are "
    f"refused until it is active: {ASK_FOR_THE_ACTIVATION}"
)
NOT_ACTIVE_SIMULATED = (
    "The gripper is not activated, or its calibration is still running. Motions are refused until it is active: "
    f"{CALL_THE_ACTIVATION}"
)
FAULT_LATCHED_HEALTH = "A major fault is latched ({fault}). {advice}"
AFTER_POWER_CYCLE = (
    "A gripper that is not activated and reports ActionDelayed has usually been powered off and on again: "
    "it lost its calibration and does nothing by itself."
)
STALE_FAULT = (
    "The last status received showed a major fault ({fault}), which may be stale. Motions and recoveries "
    "are refused until the link is back."
)
STATE_NOT_ACTIVE = (
    "The gripper is not activated, or its calibration is still running: its opening is not known until it is activated."
)
FAULT_DURING_MOTION = (
    "A major fault ({fault}) is latched after this motion, so the fingers may not have moved as commanded. {advice}"
)
FAULT_REPORTED = "The gripper reports {fault}."
ALL_WELL = "The gripper is reachable, active and reports no fault."
RECOVERED = (
    "The recovery handshake completed: the gripper let go of anything it held "
    "and moved its fingers through their full range."
)
RECOVERY_NOT_CLEARED = (
    "The recovery handshake completed but the gripper still reports {fault}. Do not call gripper_recover "
    f"again: ask the user to check the cause {CAUSES} or to power-cycle the gripper."
)
RECOVERY_LINK_LOST = (
    "The recovery handshake completed but the link dropped before the fault could be read, so the gripper "
    "may still be latched. Read gripper_get_health once the link is back, before acting."
)
RECOVERY_TIMEOUT = (
    "The recovery handshake did not complete in time: the fingers may have swept their full range and may "
    "still sweep, and an earlier request may still be in force. "
    "Read gripper_get_health, then gripper_get_state, before acting."
)
RECOVERABLE_UNASKED = (GripperFault.BrakeProblem, GripperFault.UnderVoltage)


class SdkBackend:
    def __init__(
        self,
        model: str,
        profile: DeviceProfile,
        connect: Callable[[], Gripper],
        name: str = REAL_BACKEND,
        *,
        recover_unasked: bool = False,
    ) -> None:
        self.name = name
        self.model = model
        self.recover_unasked = recover_unasked
        self._profile = profile
        self._connect = connect
        self._gripper: Gripper | None = None
        self._retired = False
        self._recovery_spent = False
        self._connection_lock = threading.Lock()

    def retire(self) -> bool:
        with self._connection_lock:
            if self._gripper is not None:
                return False
            self._retired = True
            return True

    def opening_range_mm(self) -> tuple[float, float]:
        return self._profile.min_opening * MM_PER_M, self._profile.max_opening * MM_PER_M

    def speed_range_mm_s(self) -> tuple[float, float]:
        return self._profile.min_speed * MM_PER_M, self._profile.max_speed * MM_PER_M

    def read_state(self) -> BackendState:
        gripper = self._connected()
        return self._state_of(gripper, sdk.get_health(gripper))

    def move_to(self, opening_mm: float, effort: float, speed_mm_s: float, timeout_s: float) -> BackendMotion:
        gripper = self._connected()
        refusal = self._refusal(gripper)
        if refusal is not None:
            return refusal
        result = sdk.move_to(
            gripper,
            opening_mm / MM_PER_M,
            self._profile,
            speed=speed_mm_s / MM_PER_M,
            effort=effort,
            timeout=timedelta(seconds=timeout_s),
        )
        if result.outcome == MotionOutcome.NotSent:
            return BackendMotion(OUTCOMES[result.outcome], None, DETAILS[result.outcome].format(timeout=timeout_s))
        health = sdk.get_health(gripper)
        final_opening_mm = self._state_of(gripper, health).opening_mm
        detail = DETAILS[result.outcome].format(timeout=timeout_s)
        if health.reachable and health.has_major_fault:
            fault_detail = FAULT_DURING_MOTION.format(
                fault=sdk.describe_faults(health.fault), advice=self._advice(health)
            )
            kept = f" {detail}" if result.outcome == MotionOutcome.TimedOut else ""
            return BackendMotion("incomplete", final_opening_mm, fault_detail + kept)
        if result.outcome in (MotionOutcome.Reached, MotionOutcome.StoppedOnObject):
            self._recovery_spent = False
        return BackendMotion(OUTCOMES[result.outcome], final_opening_mm, detail)

    def health(self) -> BackendHealth:
        health = sdk.get_health(self._connected())
        fault = sdk.describe_faults(health.fault)
        latched = health.has_major_fault
        return BackendHealth(
            reachable=health.reachable,
            active=health.active,
            fault=fault,
            fault_needs_recover=latched,
            detail=self._describe_health(health, fault, latched),
        )

    def activate(self) -> BackendActivation:
        result = sdk.activate(self._connected())
        if result == ActivationResult.Activated:
            return BackendActivation("activated", ACTIVATED)
        if result == ActivationResult.AlreadyActive:
            return BackendActivation("activated", ALREADY_ACTIVE)
        if result == ActivationResult.FaultLatched:
            return BackendActivation("refused", ACTIVATION_FAULT)
        return BackendActivation("incomplete", ACTIVATION_TIMEOUT)

    def recover(self) -> BackendRecovery:
        recovery = self._recovery_of(self._connected())
        self._recovery_spent = True
        return recovery

    def _recovery_of(self, gripper: Gripper) -> BackendRecovery:
        if sdk.recover_from_fault(gripper) != ActivationResult.Activated:
            return BackendRecovery("incomplete", RECOVERY_TIMEOUT)
        health = sdk.get_health(gripper)
        if not health.reachable:
            return BackendRecovery("incomplete", RECOVERY_LINK_LOST)
        if health.has_major_fault:
            return BackendRecovery("incomplete", RECOVERY_NOT_CLEARED.format(fault=sdk.describe_faults(health.fault)))
        return BackendRecovery("recovered", RECOVERED)

    def _advice(self, health: sdk.Health) -> str:
        return recovery_advice(health, self.recover_unasked and not self._recovery_spent)

    def _state_of(self, gripper: Gripper, health: sdk.Health) -> BackendState:
        if not health.reachable:
            return BackendState(None, None, NOT_REACHABLE_STATE)
        if not health.active:
            return BackendState(None, None, STATE_NOT_ACTIVE)
        state = sdk.get_state(gripper, self._profile)
        return BackendState(to_mm(state.opening_metres), DETECTIONS[state.object_detection])

    def _connected(self) -> Gripper:
        with self._connection_lock:
            if self._retired:
                raise ConfigurationError(RETIRED)
            if self._gripper is None:
                self._gripper = self._connect()
            return self._gripper

    def _refusal(self, gripper: Gripper) -> BackendMotion | None:
        health = sdk.get_health(gripper)
        if not health.reachable:
            return BackendMotion("refused", None, NOT_REACHABLE_MOTION)
        if health.has_major_fault:
            fault = sdk.describe_faults(health.fault)
            return BackendMotion("refused", None, FAULT_LATCHED_MOTION.format(fault=fault, advice=self._advice(health)))
        if not health.active:
            simulated = self.name == SIMULATED_BACKEND
            return BackendMotion("refused", None, NOT_ACTIVE_MOTION_SIMULATED if simulated else NOT_ACTIVE_MOTION)
        return None

    def _describe_health(self, health: sdk.Health, fault: str | None, latched: bool) -> str:
        notes = []
        if not health.reachable:
            notes.append(LINK_DOWN)
        elif not health.active and not latched:
            notes.append(NOT_ACTIVE_SIMULATED if self.name == SIMULATED_BACKEND else NOT_ACTIVE)
        if latched and not health.reachable:
            notes.append(STALE_FAULT.format(fault=fault))
        elif latched:
            notes.append(FAULT_LATCHED_HEALTH.format(fault=fault, advice=self._advice(health)))
        elif fault is not None:
            notes.append(FAULT_REPORTED.format(fault=fault))
        if health.reachable and not health.active and health.fault.gripper_fault() == GripperFault.ActionDelayed:
            notes.append(AFTER_POWER_CYCLE)
        return " ".join(notes) or ALL_WELL


def to_mm(metres: float | None) -> float | None:
    return None if metres is None else metres * MM_PER_M


def recovery_advice(health: sdk.Health, recover_unasked: bool) -> str:
    fault = health.fault
    no_controller_fault = fault.controller_fault() == sdk.ControllerFault.None_
    if recover_unasked and no_controller_fault and fault.gripper_fault() in RECOVERABLE_UNASKED:
        return CHECK_THE_CAUSE_UNASKED
    return CHECK_THE_CAUSE if no_controller_fault else CHECK_THE_CONTROLLER_CAUSE
