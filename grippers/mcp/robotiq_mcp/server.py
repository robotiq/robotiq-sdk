import asyncio
import os
from collections.abc import Callable
from inspect import cleandoc
from typing import Annotated, Any

import anyio.to_thread
from fastmcp import Context, FastMCP
from mcp_types import InputRequiredResult
from pydantic import Field

from robotiq_mcp import __version__
from robotiq_mcp.backend import RECOVERY_EFFECT, SAFETY_NOTICE, SWEEP_WARNING
from robotiq_mcp.confirmation import Confirmation, activation_question, recovery_question
from robotiq_mcp.connection import TESTED_MODELS, UNTESTED_MODELS, configure, simulation_requested
from robotiq_mcp.defaults import DEFAULT_EFFORT, REAL_BACKEND, SIMULATED_BACKEND
from robotiq_mcp.discovery import discover_grippers
from robotiq_mcp.errors import DiscoveryError
from robotiq_mcp.models import (
    GripperActivationResult,
    GripperConfiguration,
    GripperHealth,
    GripperInfo,
    GripperMotionResult,
    GripperRecoveryResult,
    GripperState,
)
from robotiq_mcp.service import GripperService

Finite = Annotated[float, Field(strict=True, allow_inf_nan=False)]
GripperName = Annotated[str, Field(description="Name of the gripper, from gripper_list_grippers")]
Position = Annotated[
    Finite,
    Field(description="Target opening in millimetres, 0.0 (closed) up to the model's max opening; clamped outside it"),
]
Effort = Annotated[
    Finite | None,
    Field(
        description=(
            "Grip effort from 0.0 (the gripper's minimum force) to 1.0 (its maximum), clamped; "
            f"default {DEFAULT_EFFORT:g}. Not a force in newtons: the force depends on the speed, the fingers and "
            "the object. Lower it, and the speed, for fragile objects"
        )
    ),
]
Speed = Annotated[
    Finite | None,
    Field(
        description=(
            "Speed of each finger in mm/s, clamped to min_speed_mm_s to max_speed_mm_s (see "
            "gripper_list_grippers); default full speed"
        )
    ),
]

NOTICE_BEFORE_ACTIVATING = (
    "Before the first motion of a session, and when a motion is refused because the gripper is not active, give "
    "the user the safety notice from the description of gripper_activate, then call it: the user is asked to "
    "confirm. Motions are refused until the user has confirmed it once; after that, do not ask for each motion "
    "yourself."
)
RECOVER_ON_REQUEST = (
    "Call gripper_recover only when the user's own message asks for it, and otherwise say the user can ask for it."
)
ASK_FIRST = (
    f"gripper_activate and gripper_recover both sweep the fingers through their full range. "
    f"{NOTICE_BEFORE_ACTIVATING} {RECOVER_ON_REQUEST}"
)
BASE_INSTRUCTIONS = (
    "Tools for controlling a Robotiq 2F adaptive gripper. Call gripper_list_grippers to discover the "
    "gripper's name, and pass it as gripper_name to every other tool. Openings are in millimetres: 0.0 is "
    "fully closed; fully open is the model's max opening, reported by gripper_list_grippers. Openings are "
    "nominal: trust them to a millimetre or two, and they assume the parallel-finger mode of a 2F: around a "
    "round object they are not an object width. Every motion returns an outcome field that says how it "
    "ended; read that rather than inferring it. refused means nothing was sent to the gripper; the detail "
    "says why. stopped_on_object means the fingers met something; whether that is a grasp is for the caller "
    "to judge. A thin or flat part near the closed end may go undetected: reached with object_detected=false "
    "does not prove that nothing is held. incomplete means the call stopped waiting, or that a major fault "
    "latched during the motion; nothing was cancelled and the fingers may still move: read "
    "gripper_get_health, then gripper_get_state, before acting. The fingers can pinch: keep hands clear of "
    "them while the server is connected, because after incomplete they can still move. If the user names a "
    "gripper that gripper_list_grippers does not list, do not use another one in its place: say which "
    "grippers there are and ask which one they mean. A motion is refused while the gripper is not active "
    "(active=false in gripper_get_health) or a major fault is latched."
)
INSTRUCTIONS = f"{BASE_INSTRUCTIONS} {ASK_FIRST}"

SIMULATED_NOTE = (
    " This server drives a simulated gripper: nothing real moves. Say the results are simulated, skip the "
    "finger warnings, and call gripper_activate without asking when a motion is refused because the gripper is "
    "not active; finger wording in details and descriptions is written for a real gripper and does not "
    "describe this one. Only while results say "
    f'backend="{SIMULATED_BACKEND}": any other value, such as "{REAL_BACKEND}", is real and every warning stands.'
)
SIMULATED_INSTRUCTIONS = f"{BASE_INSTRUCTIONS} {RECOVER_ON_REQUEST}{SIMULATED_NOTE}"
ACTIVATE_WHEN = (
    f"tell the user that {SWEEP_WARNING} before every call, and call it again whenever a motion is refused "
    "because the gripper is not active; the user is asked to confirm each call"
)
NOTICE_ROLE = (
    "Call it before the first motion of a session, even for a gripper that is already active, which it leaves "
    "alone: the motion tools refuse until the user has confirmed it once, and it is how the user confirms the safety "
    f"notice. Safety notice to give the user before the call: {SAFETY_NOTICE}"
)
ACTIVATE_WHEN_SIMULATED = (
    "this server drives a simulated gripper, so call it when a motion is refused because the gripper is not "
    "active: nothing real moves"
)
RECOVER_WHEN = "call it only when the user's own message asks for the recovery, and tell them that before the call"
OBJECT_STAYS_IN_THE_JAWS = (
    "If the object stays between the fingers, the sweep calibrates on it and the calibration is wrong: tell the "
    "user to power-cycle the gripper and to ask for the activation once the jaws are clear."
)
SERVER_NAME = "robotiq_gripper_mcp"
SIMULATED_SERVER_NAME = "robotiq_gripper_mcp_simulated"

READ_ONLY = {
    "read_only_hint": True,
    "destructive_hint": False,
    "idempotent_hint": True,
    "open_world_hint": True,
}
MOVES = {
    "read_only_hint": False,
    "destructive_hint": True,
    "idempotent_hint": True,
    "open_world_hint": True,
}
RECOVERS = {**MOVES, "idempotent_hint": False}
CONSENT_ON_EVERY_CALL = {"anthropic/requiresUserInteraction": True}


def describe(text: str) -> str:
    return cleandoc(text).strip()


def build_mcp(service: GripperService, simulated: bool = False) -> FastMCP:
    activate_when = ACTIVATE_WHEN_SIMULATED if simulated else ACTIVATE_WHEN
    consent = None if simulated else CONSENT_ON_EVERY_CALL
    notice_role = "" if simulated else NOTICE_ROLE
    activate_title = (
        "Activate gripper (sweeps the fingers through their full range if it is not active)"
        if simulated
        else "Activate gripper after the safety notice (sweeps the fingers through their full range if it is not active)"
    )
    mcp = FastMCP(
        SIMULATED_SERVER_NAME if simulated else SERVER_NAME,
        instructions=SIMULATED_INSTRUCTIONS if simulated else INSTRUCTIONS,
        version=__version__,
    )
    command_locks: dict[str, asyncio.Lock] = {}
    confirmation = Confirmation()

    async def run_locked[T](call: Callable[..., T], gripper_name: str, *arguments: Any) -> T:
        async with command_locks.setdefault(gripper_name, asyncio.Lock()):
            return await anyio.to_thread.run_sync(call, gripper_name, *arguments)

    async def run_command[T](call: Callable[..., T], gripper_name: str, *arguments: Any) -> T:
        await anyio.to_thread.run_sync(service.require_known, gripper_name)
        return await run_locked(call, gripper_name, *arguments)

    async def run_confirmed[T](
        ctx: Context,
        question: str,
        why_not: Callable[[str], str | None],
        command: Callable[[str], T],
        refuse: Callable[[str, str], T],
        gripper_name: str,
    ) -> T | InputRequiredResult:
        if simulated:
            return await run_command(command, gripper_name)
        verdict: InputRequiredResult | str | None = await run_locked(why_not, gripper_name)
        if verdict is None:
            verdict = await confirmation.ask_to_confirm(ctx, question)
        if isinstance(verdict, InputRequiredResult):
            return verdict
        if verdict is not None:
            return await anyio.to_thread.run_sync(refuse, gripper_name, verdict)
        return await run_locked(command, gripper_name)

    @mcp.tool(
        name="gripper_list_grippers",
        annotations={**READ_ONLY, "open_world_hint": False, "title": "List grippers"},
        description=describe(
            f"""
            List the configured grippers. Call it before any other gripper tool, and again after any
            reconnect or when the model or the fully-open width is needed.

            Returns each gripper's name, model, backend, fully-open width in millimetres and finger
            speed range in mm/s. The backend is "{REAL_BACKEND}" for a real gripper and
            "{SIMULATED_BACKEND}" for a simulation: then no real gripper is driven and nothing moves,
            whether or not one is plugged in. Use the returned name as the gripper_name argument of
            every other tool.
            Does not contact the gripper.
            """
        ),
    )
    def gripper_list_grippers() -> list[GripperInfo]:
        return service.list_grippers()

    @mcp.tool(
        name="gripper_configure",
        annotations={
            "read_only_hint": False,
            "destructive_hint": False,
            "idempotent_hint": True,
            "open_world_hint": False,
            "title": "Set the gripper model and port",
        },
        description=describe(
            """
            Tell the server which Robotiq gripper is connected and, when needed, which serial port it is
            on. Use it when a tool says that the gripper model is not set or is unknown, or that the port
            was not found or that several were found: ask the user and never guess the model or the port,
            then call this tool with their answer and repeat the user's request if it still stands.

            It replaces any model or port that whoever runs the server set, and says what it replaced.
            It sends nothing to the gripper and moves nothing: the values apply at the next call that
            needs the gripper. It is refused once the gripper has been used (read, moved, activated or
            recovered): then the server has to be restarted first.
            """
        ),
    )
    def gripper_configure(
        model: Annotated[
            str,
            Field(
                description=(
                    f"Required each time. The model the user named: {' or '.join(TESTED_MODELS)} (the Hand-E "
                    f"names {', '.join(UNTESTED_MODELS)} are accepted and not tested)"
                )
            ),
        ],
        port: Annotated[
            str | None,
            Field(
                description=(
                    "The serial port, for example /dev/ttyUSB0 or COM3: a port that this computer lists, its "
                    "stable name, or a device file such as a pseudo-terminal; anything else is refused. Omit it "
                    "to keep the current one; an empty string goes back to finding the port automatically"
                )
            ),
        ] = None,
    ) -> GripperConfiguration:
        return service.configure(model, port)

    @mcp.tool(
        name="gripper_get_state",
        annotations={**READ_ONLY, "title": "Read gripper opening"},
        description=describe(
            """
            Read the current opening of one gripper. Use it when the user asks how open the gripper is,
            and after a motion that ended incomplete.

            Returns the opening in millimetres (0.0 closed, the model's max opening fully open), null
            when the gripper is not reachable or not activated, and whether the gripper's own object
            detection reports that the fingers stopped on something. Reads the latest status and moves
            nothing.
            """
        ),
    )
    def gripper_get_state(gripper_name: GripperName) -> GripperState:
        return service.get_state(gripper_name)

    @mcp.tool(
        name="gripper_open",
        annotations={**MOVES, "title": "Open gripper"},
        description=(
            "Open one gripper fully. Use it when the user asks to open the gripper or to let go of a part. "
            "To release a firmly held part, pass a high effort: the SDK documents that a release needs high "
            "force and speed."
        ),
    )
    async def gripper_open(
        gripper_name: GripperName,
        effort: Effort = None,
        speed_mm_s: Speed = None,
    ) -> GripperMotionResult:
        return await run_command(service.open_fully, gripper_name, effort, speed_mm_s)

    @mcp.tool(
        name="gripper_close",
        annotations={**MOVES, "title": "Close gripper"},
        description=(
            "Close one gripper fully. Use it when the user asks to close the gripper or to grip a part. "
            'A full close with nothing between the fingers is outcome="reached".'
        ),
    )
    async def gripper_close(
        gripper_name: GripperName,
        effort: Effort = None,
        speed_mm_s: Speed = None,
    ) -> GripperMotionResult:
        return await run_command(service.close_fully, gripper_name, effort, speed_mm_s)

    @mcp.tool(
        name="gripper_move_to",
        annotations={**MOVES, "title": "Move gripper to an opening"},
        description=(
            "Move one gripper to a specific opening. Use it when the user gives an opening in millimetres or "
            "asks for a partial open or close; for fully open or fully closed use gripper_open or gripper_close."
        ),
    )
    async def gripper_move_to(
        gripper_name: GripperName,
        position_mm: Position,
        effort: Effort = None,
        speed_mm_s: Speed = None,
    ) -> GripperMotionResult:
        return await run_command(service.move_to_opening, gripper_name, position_mm, effort, speed_mm_s)

    @mcp.tool(
        name="gripper_get_health",
        annotations={**READ_ONLY, "title": "Check gripper health"},
        description=describe(
            """
            Check whether one gripper is reachable, activated and free of faults. Call it before
            concluding that a refused or incomplete motion means broken hardware.

            Returns reachable, active, the fault the gripper reports and fault_needs_recover. Reads the
            latest status and moves nothing.
            """
        ),
    )
    def gripper_get_health(gripper_name: GripperName) -> GripperHealth:
        return service.get_health(gripper_name)

    @mcp.tool(
        name="gripper_activate",
        annotations={**RECOVERS, "title": activate_title},
        meta=consent,
        description=describe(
            f"""
            Activate one gripper that is not active (active=false in gripper_get_health), for example one
            that was just powered or whose 24 V was cut. The motion tools refuse until it is active.
            {notice_role}

            The calibration moves the fingers through their full range, which can crush or drop anything
            between them, and a calibration done on an object is wrong: {activate_when}.
            An active gripper is left alone. Refused when a major fault is latched (gripper_get_health says
            what can be done), when the gripper is not reachable and when the user does not confirm.
            outcome="incomplete" means the calibration may still be running: do not call it again, and read
            gripper_get_health, then gripper_get_state, before acting.
            """
        ),
    )
    async def gripper_activate(
        gripper_name: GripperName, ctx: Context
    ) -> GripperActivationResult | InputRequiredResult:
        return await run_confirmed(
            ctx,
            activation_question(gripper_name),
            service.why_not_activate,
            service.activate,
            service.refuse_activation,
            gripper_name,
        )

    @mcp.tool(
        name="gripper_recover",
        annotations={**RECOVERS, "title": "Recover gripper from a fault (releases what it holds, sweeps the fingers)"},
        meta=consent,
        description=describe(
            f"""
            Reset one gripper that reports a latched major fault.

            The reset {RECOVERY_EFFECT}: {RECOVER_WHEN}.
            {OBJECT_STAYS_IN_THE_JAWS}

            Only for a gripper whose gripper_get_health shows fault_needs_recover=true: it is refused
            when no major fault is latched, when the gripper is not reachable and when the user does not
            confirm. outcome="incomplete" means the fingers may still be sweeping their full range, that the
            gripper still reports the fault afterwards, or that the link dropped before the fault could be
            read: then do not call it again, and read gripper_get_health, then gripper_get_state, before
            acting.
            """
        ),
    )
    async def gripper_recover(gripper_name: GripperName, ctx: Context) -> GripperRecoveryResult | InputRequiredResult:
        return await run_confirmed(
            ctx,
            recovery_question(gripper_name),
            service.why_not_recover,
            service.recover,
            service.refuse_recovery,
            gripper_name,
        )

    return mcp


def main() -> None:
    environment = dict(os.environ)
    try:
        simulated = simulation_requested(environment)
    except DiscoveryError:
        simulated = False
    service = GripperService(
        lambda: discover_grippers(environment),
        lambda model, port: configure(environment, model, port),
        require_notice=not simulated,
    )
    build_mcp(service, simulated).run(transport="stdio", show_banner=False)
