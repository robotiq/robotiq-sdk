from collections.abc import Callable, Mapping

from robotiq_mcp import connection
from robotiq_mcp.backend import GripperBackend
from robotiq_mcp.defaults import GRIPPER_NAME, SIMULATED_BACKEND

DISCOVERERS: list[Callable[[Mapping[str, str]], GripperBackend]] = [connection.discover]


def discover_grippers(environment: Mapping[str, str]) -> dict[str, GripperBackend]:
    backends = [discoverer(environment) for discoverer in DISCOVERERS]
    return {gripper_name(index, backend): backend for index, backend in enumerate(backends)}


def gripper_name(index: int, backend: GripperBackend) -> str:
    name = GRIPPER_NAME if index == 0 else f"{GRIPPER_NAME}_{index + 1}"
    return f"{name}_{SIMULATED_BACKEND}" if backend.name == SIMULATED_BACKEND else name
