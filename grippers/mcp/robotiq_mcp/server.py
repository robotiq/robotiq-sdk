import asyncio
import os
from collections.abc import Callable
from inspect import cleandoc
from typing import Annotated, Any

import anyio.to_thread
from fastmcp import FastMCP
from pydantic import Field

from robotiq_mcp import __version__
from robotiq_mcp.config import DEFAULT_EFFORT, MOTION_TIMEOUT_S
from robotiq_mcp.discovery import discover_grippers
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
from robotiq_mcp.two_finger import MODELS, TESTED_MODELS, configure

Finite = Annotated[float, Field(strict=True, allow_inf_nan=False)]

INSTRUCTIONS = (
    "Tools for controlling a Robotiq 2F adaptive gripper. Call gripper_list_grippers to discover the "
    "gripper's name, and pass it as gripper_name to every other tool. Openings are in millimetres: 0.0 is "
    "fully closed; fully open is the model's max opening, reported by gripper_list_grippers. Openings are "
    "nominal: trust them to a millimetre or two, and they assume the parallel-finger mode of a 2F: around a "
    "round object they are not an object width. Every motion returns an outcome field that says how it "
    "ended; read that rather than inferring it. refused means nothing was sent to the gripper; the detail "
    "says why. stopped_on_object means the fingers met something; whether that is a grasp is for the caller "
    "to judge. incomplete means the call stopped waiting, or that a major fault latched during the motion; "
    "nothing was cancelled and the fingers may still move: read gripper_get_health, then gripper_get_state, "
    "before acting. The fingers can pinch: keep hands clear of them while the server is connected, because "
    "after incomplete they can still move. If the user names a gripper that gripper_list_grippers does not "
    "list, do not use another one in its place: say which grippers there are and ask which one they mean. "
    "A gripper that is not active (active=false in gripper_get_health) refuses every motion until "
    "gripper_activate has activated it. That sweeps the fingers through their full range: unless the user has "
    "already said that the fingers and what is near them are clear, tell them and ask before calling it."
)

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

STOP_NOTE = (
    'Stopping on something before the commanded position is outcome="stopped_on_object" with '
    "object_detected=true; whether that is a grasp or an obstruction is the caller's call. A thin or flat "
    'part near the closed end may not be detected: outcome="reached" with object_detected=false does not '
    "prove that nothing is held, and the opening cannot reveal it either."
)
INCOMPLETE_NOTE = (
    f'outcome="incomplete" means the call stopped waiting (after {MOTION_TIMEOUT_S:g} s) or that a major fault '
    "latched during the motion. Nothing is cancelled: a timed-out motion stays in force and the fingers may "
    "still move afterwards, for example when a lost link comes back. There is no stop command; another motion "
    "replaces it. Read gripper_get_health, then gripper_get_state, before acting."
)
ACTIVATION_NOTE = "A gripper that is not active refuses the motion: see gripper_activate."
GRIPPER_ARG = "gripper_name: Name of the gripper (see gripper_list_grippers)."
POSITION_ARG = (
    "position_mm: Target opening in millimetres, 0.0 (closed) up to the model's max opening. "
    "Values outside that range are clamped. Nominal: trust it to a millimetre or two."
)
EFFORT_ARG = (
    "effort: Grip effort from 0.0 (the gripper's minimum force) to 1.0 (its maximum), clamped. Omit for "
    f"the default of {DEFAULT_EFFORT:g}; lower it for fragile objects. Not a force in newtons: the force "
    "applied depends on the speed, the fingers and the object. Asking again for the opening you last requested "
    "(for example closing again after a close that stopped on a part) changes nothing, whatever the effort. "
    "To raise the grip, request an opening more than 1 mm away that is still narrower than "
    "achieved_opening_mm. To lower it, open fully with a high effort (the SDK documents that a release needs "
    "high force and speed), then close again with the lower effort."
)
SPEED_ARG = (
    "speed_mm_s: Speed of each finger in mm/s, clamped to min_speed_mm_s to max_speed_mm_s (see "
    "gripper_list_grippers). Omit for full speed; slow down for fragile or light objects."
)


def describe(text: str) -> str:
    return cleandoc(text).strip()


def motion_description(summary: str, *args: str) -> str:
    listed = "\n".join(f"    {arg}" for arg in (GRIPPER_ARG, *args, EFFORT_ARG, SPEED_ARG))
    return f"{summary}\n\n{STOP_NOTE}\n\n{INCOMPLETE_NOTE}\n\n{ACTIVATION_NOTE}\n\nArgs:\n{listed}"


def build_mcp(service: GripperService) -> FastMCP:
    mcp = FastMCP("robotiq_gripper_mcp", instructions=INSTRUCTIONS, version=__version__)
    command_locks: dict[str, asyncio.Lock] = {}

    async def run_command[T](call: Callable[..., T], gripper_name: str, *arguments: Any) -> T:
        await anyio.to_thread.run_sync(service.require_known, gripper_name)
        async with command_locks.setdefault(gripper_name, asyncio.Lock()):
            return await anyio.to_thread.run_sync(call, gripper_name, *arguments)

    @mcp.tool(
        name="gripper_list_grippers",
        annotations={**READ_ONLY, "open_world_hint": False, "title": "List grippers"},
        description=describe(
            """
            List the configured grippers. Call it before any other tool, and again when the model
            or the fully-open width is needed.

            Returns each gripper's name, model, backend, fully-open width in millimetres and finger
            speed range in mm/s. Use the returned name as the gripper_name argument of every other
            tool. Does not contact the gripper.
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
            f"""
            Tell the server which Robotiq gripper is connected and, when needed, which serial port
            it is on. Use it when a tool says that the gripper model is not set or is unknown, or that
            the port was not found or that several were found: ask the user and never guess the model or
            the port, then call this tool with their answer and repeat the user's request if it still
            stands.

            It replaces any model or port that whoever runs the server set, and says what it replaced.
            It sends nothing to the gripper and moves nothing: the values apply at the next call that
            needs the gripper. It is refused once the gripper has been used (read, moved or recovered):
            then the server has to be restarted first.

            Args:
                model: Required each time. The model the user named: {" or ".join(TESTED_MODELS)} (the Hand-E names
                    {", ".join(MODELS[len(TESTED_MODELS) :])} are accepted and not tested).
                port: The serial port, for example /dev/ttyUSB0 or COM3: a port that this computer lists,
                    its stable name, or a device file such as a pseudo-terminal; anything else is refused.
                    Omit it to keep the current one; an empty string goes back to finding the port
                    automatically.
            """
        ),
    )
    def gripper_configure(model: str, port: str | None = None) -> GripperConfiguration:
        return service.configure(model, port)

    @mcp.tool(
        name="gripper_get_state",
        annotations={**READ_ONLY, "title": "Read gripper opening"},
        description=describe(
            """
            Read the current opening of one gripper. Use it when the user asks how open the gripper
            is, and after a motion that ended incomplete.

            Returns the opening in millimetres (0.0 closed, the model's max opening fully open) and
            whether the gripper's own object detection reports that the fingers stopped on something
            (null while they move, or before any motion has been requested since activation). The
            opening is nominal: trust it to a millimetre or two. It is null when the gripper is not
            reachable and when it is not activated (a gripper that was just powered needs
            gripper_activate). A thin or flat part near the closed end may not be detected:
            object_detected=false does not prove that nothing is held, and the opening cannot reveal it
            either. Reads the latest status and moves nothing.

            Args:
                gripper_name: Name of the gripper (see gripper_list_grippers).
            """
        ),
    )
    def gripper_get_state(gripper_name: str) -> GripperState:
        return service.get_state(gripper_name)

    @mcp.tool(
        name="gripper_open",
        annotations={**MOVES, "title": "Open gripper"},
        description=motion_description(
            "Open one gripper fully. Use it when the user asks to open the gripper or to let go of a part. "
            "To release a firmly held part, pass a high effort: the SDK documents that a release needs high "
            "force and speed."
        ),
    )
    async def gripper_open(
        gripper_name: str,
        effort: Finite | None = None,
        speed_mm_s: Finite | None = None,
    ) -> GripperMotionResult:
        return await run_command(service.open_fully, gripper_name, effort, speed_mm_s)

    @mcp.tool(
        name="gripper_close",
        annotations={**MOVES, "title": "Close gripper"},
        description=motion_description(
            "Close one gripper fully. Use it when the user asks to close the gripper or to grip a part. "
            'A full close with nothing between the fingers is outcome="reached".'
        ),
    )
    async def gripper_close(
        gripper_name: str,
        effort: Finite | None = None,
        speed_mm_s: Finite | None = None,
    ) -> GripperMotionResult:
        return await run_command(service.close_fully, gripper_name, effort, speed_mm_s)

    @mcp.tool(
        name="gripper_move_to",
        annotations={**MOVES, "title": "Move gripper to an opening"},
        description=motion_description(
            "Move one gripper to a specific opening. Use it when the user gives an opening in millimetres or asks "
            "for a partial open or close; for fully open or fully closed use gripper_open or gripper_close.",
            POSITION_ARG,
        ),
    )
    async def gripper_move_to(
        gripper_name: str,
        position_mm: Finite,
        effort: Finite | None = None,
        speed_mm_s: Finite | None = None,
    ) -> GripperMotionResult:
        return await run_command(service.move_to_opening, gripper_name, position_mm, effort, speed_mm_s)

    @mcp.tool(
        name="gripper_get_health",
        annotations={**READ_ONLY, "title": "Check gripper health"},
        description=describe(
            """
            Check whether one gripper is reachable, activated and free of faults.

            Returns reachable, active, the fault the gripper reports and fault_needs_recover. Call this
            before concluding that a refused or incomplete motion means broken hardware. Reads the
            latest status and moves nothing: a gripper that is not active needs gripper_activate.

            Args:
                gripper_name: Name of the gripper (see gripper_list_grippers).
            """
        ),
    )
    def gripper_get_health(gripper_name: str) -> GripperHealth:
        return service.get_health(gripper_name)

    @mcp.tool(
        name="gripper_activate",
        annotations={**RECOVERS, "title": "Activate gripper"},
        description=describe(
            """
            Activate one gripper that is not active (active=false in gripper_get_health), for example one
            that was just powered or whose 24 V was cut. The motion tools refuse until it is active.

            Activation calibrates the gripper by moving the fingers through their full range, which can
            crush or drop anything between them, and a calibration done on an object is wrong: call it only
            when the jaws are empty and clear, and unless the user has already said so, tell them and ask first.
            A gripper that is already active is left alone. Refused when a major fault is latched (use
            gripper_recover) and when the gripper is not reachable.
            outcome="incomplete" means the call stopped waiting while the calibration may still be
            running: do not call it again, and read gripper_get_health, then gripper_get_state, before
            acting.

            Args:
                gripper_name: Name of the gripper (see gripper_list_grippers).
            """
        ),
    )
    async def gripper_activate(gripper_name: str) -> GripperActivationResult:
        return await run_command(service.activate, gripper_name)

    @mcp.tool(
        name="gripper_recover",
        annotations={**RECOVERS, "title": "Recover gripper from a fault"},
        description=describe(
            """
            Reset one gripper that reports a latched major fault.

            The reset releases anything the gripper holds and moves the fingers through their full
            range: call it only when the user has asked for the recovery or agreed to it. Only for a
            gripper whose gripper_get_health shows fault_needs_recover=true: it is refused when no major
            fault is latched and when the gripper is not reachable.
            outcome="incomplete" means the fingers may still be sweeping their full range, that the
            gripper still reports the fault afterwards, or that the link dropped before the fault could
            be read: then do not call it again, and read gripper_get_health, then gripper_get_state,
            before acting.

            Args:
                gripper_name: Name of the gripper (see gripper_list_grippers).
            """
        ),
    )
    async def gripper_recover(gripper_name: str) -> GripperRecoveryResult:
        return await run_command(service.recover, gripper_name)

    return mcp


def main() -> None:
    environment = dict(os.environ)
    service = GripperService(
        lambda: discover_grippers(environment),
        lambda model, port: configure(environment, model, port),
    )
    build_mcp(service).run(transport="stdio", show_banner=False)
