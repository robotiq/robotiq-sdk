import os
import re
import stat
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
MODELS = tuple(sdk.profile_names())
UNTESTED_MODELS = tuple(name for name in MODELS if name not in TESTED_MODELS)
FTDI_VENDOR_ID = 0x0403

APPLIES_AFTER_RECONNECT = (
    "The change applies once the server is reconnected from the client's MCP settings (in Claude Code, "
    "run /mcp) or the client is restarted."
)
MISSING_MODEL = (
    f"The gripper model is not set. Ask the user which Robotiq gripper model they have and never guess it, then "
    f"call gripper_configure with its name: {' or '.join(TESTED_MODELS)} (the Hand-E names "
    f"{', '.join(UNTESTED_MODELS)} are accepted but not tested yet). Whoever runs the server can "
    f"instead set the {MODEL_VARIABLE} environment variable of this MCP server. {APPLIES_AFTER_RECONNECT}"
)
UNKNOWN_MODEL = (
    f"Unknown gripper model '{{model}}'. Ask the user which Robotiq gripper model they have, then call "
    f"gripper_configure with one of: {', '.join(MODELS)}. Whoever runs the server can instead set "
    f"{MODEL_VARIABLE} to one of them. {APPLIES_AFTER_RECONNECT}"
)
NO_PORT = (
    f"No Robotiq gripper port was found: no FTDI USB serial port (vendor 0x0403) is connected. Plug in the "
    f"gripper's USB cable and try again, or ask the user for its port (for example /dev/ttyUSB0 or COM3) and "
    f"call gripper_configure with the model and that port; whoever runs the server can set {PORT_VARIABLE} "
    f"instead. USB serial ports found: {{ports}}."
)
SEVERAL_PORTS = (
    f"Several FTDI USB serial ports were found: {{ports}}. Ask the user which one is the gripper's and call "
    f"gripper_configure with the model and that port; whoever runs the server can set {PORT_VARIABLE} instead."
)
PORT_BUSY = (
    "The port {port} is in use by another program. Close it (another MCP server, a Robotiq tool or a "
    "serial terminal) and try again."
)
PERMISSION_DENIED_LINUX = (
    "Permission denied on {port}. On Linux, add the user to the group that owns the port (usually dialout, "
    "uucp on some distributions; see ls -l {port}), for example sudo usermod -aG dialout $USER, then log out "
    "and back in."
)
UNKNOWN_CONFIGURED_MODEL = (
    "'{model}' is not a gripper model this server knows. Use exactly one of: {names}. If the user named something "
    "else, check the name with them and call gripper_configure again."
)
UNKNOWN_PORT = (
    "{port} is not a serial port on this computer, so it was not used. USB serial ports found: {ports}. "
    "Ask the user which one is the gripper's, or to plug in the gripper's USB cable first."
)
CONFIGURED = "Nothing was sent to the gripper. The values apply to the next tool call that needs it."
EXCEPTION_PREFIX = re.compile(r"\b(?:Driver|SerialIO)Exception: ")
OPEN_FAILED = "Could not open {port}: {message}"
NO_ANSWER = (
    "{port} opened but no gripper answered. Check that the gripper is powered and plugged in, and that no "
    "other program (another MCP server, a Robotiq tool, a serial terminal) is using the port. ({message})"
)


def configure(
    environment: MutableMapping[str, str],
    model: str,
    port: str | None,
    *,
    list_ports: Callable[[], Sequence[ListPortInfo]] | None = None,
) -> GripperConfiguration:
    if sdk.profile_named(model) is None:
        raise DiscoveryError(UNKNOWN_CONFIGURED_MODEL.format(model=model, names=", ".join(MODELS)))
    if port:
        usb_ports = [found.device for found in (list_ports or comports)() if found.vid is not None]
        if not is_serial_port(port, usb_ports):
            raise DiscoveryError(UNKNOWN_PORT.format(port=port, ports=", ".join(usb_ports) or "none"))
    replaced = []
    if environment.get(MODEL_VARIABLE) not in (None, "", model):
        replaced.append(f"the model {environment[MODEL_VARIABLE]}")
    if port is not None and environment.get(PORT_VARIABLE) not in (None, "", port):
        replaced.append(f"the port {environment[PORT_VARIABLE]}")
    environment[MODEL_VARIABLE] = model
    if port is not None:
        environment[PORT_VARIABLE] = port
    detail = CONFIGURED + (f" It replaced {' and '.join(replaced)}." if replaced else "")
    return GripperConfiguration(model=model, port=environment.get(PORT_VARIABLE) or None, detail=detail)


def is_serial_port(port: str, listed: Sequence[str]) -> bool:
    if os.path.realpath(port) in {os.path.realpath(device) for device in listed}:
        return True
    try:
        return stat.S_ISCHR(os.stat(port).st_mode)
    except OSError:
        return False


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
