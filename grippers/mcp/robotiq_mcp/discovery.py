from collections.abc import Callable, Mapping

from robotiq_mcp import two_finger
from robotiq_mcp.backend import GripperBackend
from robotiq_mcp.config import GRIPPER_NAME

DISCOVERERS: list[Callable[[Mapping[str, str]], GripperBackend]] = [two_finger.discover]


def discover_grippers(environment: Mapping[str, str]) -> dict[str, GripperBackend]:
    backends = [discoverer(environment) for discoverer in DISCOVERERS]
    return {
        GRIPPER_NAME if index == 0 else f"{GRIPPER_NAME}_{index + 1}": backend for index, backend in enumerate(backends)
    }
