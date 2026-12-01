import re
import sys

import robotiq_grippers as sdk

from robotiq_mcp.errors import DiscoveryError

PORT_BUSY = (
    "The port {port} is in use by another program. Close it (another MCP server, a Robotiq tool or a "
    "serial terminal) and try again."
)
PERMISSION_DENIED_LINUX = (
    "Permission denied on {port}. On Linux, add the user to the group that owns the port (usually dialout, "
    "uucp on some distributions; see ls -l {port}), for example sudo usermod -aG dialout $USER, then log out "
    "and back in."
)
EXCEPTION_PREFIX = re.compile(r"\b(?:Driver|SerialIO)Exception: ")
OPEN_FAILED = "Could not open {port}: {message}"
NO_ANSWER = (
    "{port} opened but no gripper answered. Check that the gripper is powered and plugged in, and that no "
    "other program (another MCP server, a Robotiq tool, a serial terminal) is using the port. ({message})"
)


def open_gripper(port: str, platform: str = sys.platform) -> sdk.Gripper:
    serial = sdk.SerialConfig()
    serial.port = port
    config = sdk.ConnectionConfig()
    config.serial = serial
    try:
        return sdk.Gripper(config)
    except sdk.SerialIOException as error:
        raise DiscoveryError(describe_open_failure(port, str(error), platform)) from error
    except sdk.DriverException as error:
        raise DiscoveryError(NO_ANSWER.format(port=port, message=plain(str(error)))) from error


def describe_open_failure(port: str, message: str, platform: str) -> str:
    lowered = message.lower()
    if "busy" in lowered or "access is denied" in lowered:
        return PORT_BUSY.format(port=port)
    if "permission denied" in lowered and platform.startswith("linux"):
        return PERMISSION_DENIED_LINUX.format(port=port)
    return OPEN_FAILED.format(port=port, message=plain(message))


def plain(message: str) -> str:
    return EXCEPTION_PREFIX.sub("", message).rstrip(".")
