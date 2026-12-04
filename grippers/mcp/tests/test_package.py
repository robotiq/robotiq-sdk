import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from robotiq_mcp import __version__
from robotiq_mcp.connection import (
    BAD_SIMULATED_VALUE,
    MODEL_VARIABLE,
    PORT_VARIABLE,
    RECOVER_UNASKED_VARIABLE,
    SIMULATED_PREFIX,
    SIMULATED_VARIABLE,
    TESTED_MODELS,
    discover,
)
from robotiq_mcp.defaults import DEFAULT_EFFORT, MOTION_TIMEOUT_S, SIMULATED_BACKEND
from robotiq_mcp.discovery import discover_grippers
from robotiq_mcp.sdk_backend import RECOVERABLE_UNASKED

REPOSITORY_VERSION = (Path(__file__).parents[3] / "VERSION").read_text().strip()
README_PATH = Path(__file__).parents[1] / "README.md"


def readme_text():
    return " ".join(README_PATH.read_text().split())


def test_the_package_version_is_the_repository_version():
    assert __version__ == REPOSITORY_VERSION


@pytest.mark.parametrize("preset", [None, "custom-file"])
def test_the_framework_is_told_not_to_read_a_settings_file_whatever_the_environment_says(preset):
    environment = {name: value for name, value in os.environ.items() if name != "FASTMCP_ENV_FILE"}
    if preset is not None:
        environment["FASTMCP_ENV_FILE"] = preset

    done = subprocess.run(
        [sys.executable, "-c", "import robotiq_mcp, fastmcp; print(fastmcp.settings.model_config['env_file'])"],
        capture_output=True,
        text=True,
        env=environment,
        timeout=60,
    )

    assert done.stdout.strip() == os.devnull


def test_the_licence_shipped_with_the_package_is_the_repository_licence():
    shipped = (Path(__file__).parents[1] / "LICENSE").read_text()

    assert shipped == (Path(__file__).parents[3] / "LICENSE").read_text()


def test_the_readme_states_the_values_the_code_uses():
    readme = readme_text()

    assert f"{DEFAULT_EFFORT:g} when omitted" in readme
    assert f"after {MOTION_TIMEOUT_S:g} s" in readme
    assert all(
        name in readme
        for name in (*TESTED_MODELS, MODEL_VARIABLE, PORT_VARIABLE, SIMULATED_VARIABLE, RECOVER_UNASKED_VARIABLE)
    )


def test_the_readme_names_the_faults_recovered_unasked_the_error_of_a_bad_value_and_the_permission_rule():
    readme = readme_text()

    assert all(f"`{fault.name}`" in readme for fault in RECOVERABLE_UNASKED)
    assert f"`{RECOVER_UNASKED_VARIABLE}` is '…', which is neither 1 nor 0" in readme
    assert "`gripper_activate` and `gripper_recover` on ask-each-time" in readme
    assert "The simulated server ignores it" in readme


def test_the_documented_simulation_command_selects_the_simulation():
    command = next(
        line for line in README_PATH.read_text().splitlines() if line.startswith("claude mcp add robotiq-simulated")
    )
    arguments = shlex.split(command)
    environment = dict(pair.split("=", 1) for flag, pair in zip(arguments, arguments[1:], strict=False) if flag == "-e")

    backends = discover_grippers(environment)

    assert [backend.name for backend in backends.values()] == [SIMULATED_BACKEND]


def test_the_readme_quotes_what_the_simulated_gripper_and_the_error_say():
    readme = readme_text()
    backend = discover({"ROBOTIQ_GRIPPER_MODEL": "2f_85", "ROBOTIQ_GRIPPER_SIMULATED": "1"})
    backend.activate()
    opening = backend.move_to(40.0, DEFAULT_EFFORT, backend.speed_range_mm_s()[1], MOTION_TIMEOUT_S).final_opening_mm

    assert f"{opening:.2f}" in readme
    assert "which is neither 1 nor 0" in readme
    assert "which is neither 1 nor 0" in BAD_SIMULATED_VALUE


def test_the_readme_keeps_its_two_safety_statements_about_the_simulation():
    readme = readme_text()

    assert SIMULATED_PREFIX in readme
    assert "allow-list" in readme
