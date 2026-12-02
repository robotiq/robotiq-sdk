import re
import sys
from collections.abc import Callable, Mapping, MutableMapping, Sequence

import robotiq_grippers as sdk
from serial.tools.list_ports import comports
from serial.tools.list_ports_common import ListPortInfo

from robotiq_mcp.errors import DiscoveryError
from robotiq_mcp.models import GripperConfiguration
from robotiq_mcp.sdk_backend import SdkBackend

MODEL_VARIABLE = "ROBOTIQ_GRIPPER_MODEL"
PORT_VARIABLE = "ROBOTIQ_GRIPPER_PORT"
TESTED_MODELS = ("2f_85", "2f_140")
MODELS = TESTED_MODELS + ("hand_e", "hand_e_100", "hand_e_c10")
FTDI_VENDOR_ID = 0x0403

APPLIES_AFTER_RECONNECT = (
    "The change applies once the server is reconnected from the client's MCP settings (in Claude Code, "
    "run /mcp) or the client is restarted."
)
MISSING_MODEL = (
    f"The gripper model is not set. Ask the user which Robotiq gripper model they have, then tell them to "
    f"set the {MODEL_VARIABLE} environment variable of this MCP server to its name: "
    f"{' or '.join(TESTED_MODELS)} (the Hand-E names {', '.join(MODELS[len(TESTED_MODELS) :])} are accepted "
    f"but not tested yet). {APPLIES_AFTER_RECONNECT}"
)
UNKNOWN_MODEL = (
    f"Unknown gripper model '{{model}}'. Ask the user which Robotiq gripper model they have, then tell them "
    f"to set {MODEL_VARIABLE} to one of: {', '.join(MODELS)}. {APPLIES_AFTER_RECONNECT}"
)
NO_PORT = (
    f"No Robotiq gripper port was found: no FTDI USB serial port (vendor 0x0403) is connected. Plug in the "
    f"gripper's USB cable, or set {PORT_VARIABLE} to its port (for example /dev/ttyUSB0 or COM3). "
    f"USB serial ports found: {{ports}}."
)
SEVERAL_PORTS = f"Several FTDI USB serial ports were found: {{ports}}. Set {PORT_VARIABLE} to the gripper's port."
PORT_BUSY = (
    "The port {port} is in use by another program. Close it (another MCP server, a Robotiq tool or a "
    "serial terminal) and try again."
)
PERMISSION_DENIED_LINUX = (
    "Permission denied on {port}. On Linux, add the user to the group that owns the port (usually dialout, "
    "uucp on some distributions; see ls -l {port}), for example sudo usermod -aG dialout $USER, then log out "
    "and back in."
)
CONFIGURED = "Nothing was sent to the gripper. The values apply to the next tool call that needs it."
EXCEPTION_PREFIX = re.compile(r"\b(?:Driver|SerialIO)Exception: ")
OPEN_FAILED = "Could not open {port}: {message}"
NO_ANSWER = (
    "{port} opened but no gripper answered. Check that the gripper is powered and plugged in, and that no "
    "other program (another MCP server, a Robotiq tool, a serial terminal) is using the port. ({message})"
)


def configure(environment: MutableMapping[str, str], model: str, port: str | None) -> GripperConfiguration:
    if sdk.profile_named(model) is None:
        raise DiscoveryError(UNKNOWN_MODEL.format(model=model))
    environment[MODEL_VARIABLE] = model
    if port is not None:
        environment[PORT_VARIABLE] = port
    return GripperConfiguration(model=model, port=environment.get(PORT_VARIABLE) or None, detail=CONFIGURED)


def discover(
    environment: Mapping[str, str],
    *,
    list_ports: Callable[[], Sequence[ListPortInfo]] | None = None,
    open_port: Callable[[str], sdk.Gripper] | None = None,
) -> SdkBackend:
    model = environment.get(MODEL_VARIABLE)
    if not model:
        raise DiscoveryError(MISSING_MODEL)
    profile = sdk.profile_named(model)
    if profile is None:
        raise DiscoveryError(UNKNOWN_MODEL.format(model=model))
    open_it = open_port or open_gripper
    find_ports = list_ports or comports
    snapshot = dict(environment)
    return SdkBackend(model, profile, lambda: open_it(resolve_port(snapshot, find_ports)))


def resolve_port(environment: Mapping[str, str], list_ports: Callable[[], Sequence[ListPortInfo]]) -> str:
    configured = environment.get(PORT_VARIABLE)
    if configured:
        return configured
    present = list(list_ports())
    candidates = [port.device for port in present if port.vid == FTDI_VENDOR_ID]
    if len(candidates) == 1:
        return candidates[0]
    if candidates:
        raise DiscoveryError(SEVERAL_PORTS.format(ports=", ".join(candidates)))
    usb_ports = [port.device for port in present if port.vid is not None]
    raise DiscoveryError(NO_PORT.format(ports=", ".join(usb_ports) or "none"))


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
