from datetime import datetime

from pydantic import BaseModel, Field

from robotiq_mcp.backend import ActivationOutcome, Outcome, RecoveryOutcome


class GripperInfo(BaseModel):
    gripper_name: str
    model: str
    backend: str
    max_opening_mm: float = Field(description="Fully open, in millimetres")
    min_speed_mm_s: float = Field(description="Slowest speed of each finger a move can ask for, in mm/s")
    max_speed_mm_s: float = Field(description="Fastest speed of each finger, in mm/s; a move naming none runs at it")


class GripperConfiguration(BaseModel):
    model: str
    port: str | None = Field(description="The serial port to use; null when the port is detected automatically")
    detail: str


class GripperState(BaseModel):
    gripper_name: str
    opening_mm: float | None = Field(
        description=(
            "0.0 = closed, the model's max = fully open; null when the gripper is not reachable, is not "
            "activated, or the opening cannot be read"
        )
    )
    object_detected: bool | None = Field(
        description=(
            "The gripper's own object detection: true when the fingers stopped on something; null while "
            "the fingers move, before any motion has been requested since activation, or when it cannot be "
            "read. False does not prove that nothing is held: a thin or flat part near the closed end may "
            "not be detected, and the opening cannot reveal it either"
        )
    )
    detail: str
    backend: str
    measured_at: datetime = Field(
        description="UTC time at which this server answered; it is not the time of the gripper's own reading"
    )


class GripperMotionResult(BaseModel):
    gripper_name: str
    commanded_opening_mm: float = Field(
        description=(
            "The target after clamping to the model's range; a refused motion still carries it, but nothing was sent"
        )
    )
    achieved_opening_mm: float | None = None
    object_detected: bool | None = Field(
        description=(
            "The fingers stopped on something before the commanded position; null when the motion did not "
            "finish or was refused. False does not prove that nothing is held: a thin or flat part near the "
            "closed end may not be detected, and the opening cannot reveal it either"
        )
    )
    outcome: Outcome
    detail: str
    backend: str


class GripperHealth(BaseModel):
    gripper_name: str
    reachable: bool
    active: bool
    fault: str | None = Field(
        description="The fault the gripper reports, null when none (a communication timeout is left out)"
    )
    fault_needs_recover: bool = Field(description="A major fault is latched; gripper_recover can try to reset it")
    detail: str
    backend: str


class GripperActivationResult(BaseModel):
    gripper_name: str
    outcome: ActivationOutcome
    detail: str
    backend: str


class GripperRecoveryResult(BaseModel):
    gripper_name: str
    outcome: RecoveryOutcome
    detail: str
    backend: str
