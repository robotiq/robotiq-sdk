import os
import subprocess
import sys
from pathlib import Path

import pytest

from robotiq_mcp import __version__

REPOSITORY_VERSION = (Path(__file__).parents[3] / "VERSION").read_text().strip()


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
