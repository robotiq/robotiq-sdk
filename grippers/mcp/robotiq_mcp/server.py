from inspect import cleandoc

from fastmcp import FastMCP

from robotiq_mcp import __version__
from robotiq_mcp.models import (
    GripperHealth,
    GripperInfo,
    GripperState,
)
from robotiq_mcp.service import GripperService

INSTRUCTIONS = (
    "Tools for reading a Robotiq 2F adaptive gripper. Call gripper_list_grippers to discover the "
    "gripper's name, and pass it as gripper_name to every other tool. Openings are in millimetres: 0.0 is "
    "fully closed; fully open is the model's max opening, reported by gripper_list_grippers. Openings are "
    "nominal: trust them to a millimetre or two, and they assume the parallel-finger mode of a 2F: around a "
    "round object they are not an object width."
)

READ_ONLY = {
    "read_only_hint": True,
    "destructive_hint": False,
    "idempotent_hint": True,
    "open_world_hint": True,
}


def describe(text: str) -> str:
    return cleandoc(text).strip()


def build_mcp(service: GripperService) -> FastMCP:
    mcp = FastMCP("robotiq_gripper_mcp", instructions=INSTRUCTIONS, version=__version__)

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
            reachable and when it is not activated (a gripper that was just powered is calibrated by the
            first motion, not by this call). A thin or flat part near the closed end may not be detected:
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
        name="gripper_get_health",
        annotations={**READ_ONLY, "title": "Check gripper health"},
        description=describe(
            """
            Check whether one gripper is reachable, activated and free of faults.

            Returns reachable, active, the fault the gripper reports and fault_needs_recover. Call this
            before concluding that a refused or incomplete motion means broken hardware. Reads the
            latest status and moves nothing: a gripper that is not active is calibrated by the next
            motion, not by this call.

            Args:
                gripper_name: Name of the gripper (see gripper_list_grippers).
            """
        ),
    )
    def gripper_get_health(gripper_name: str) -> GripperHealth:
        return service.get_health(gripper_name)

    return mcp
