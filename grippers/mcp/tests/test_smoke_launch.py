import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "smoke_launch.py"


def smoke(*command):
    return subprocess.run([sys.executable, str(SCRIPT), "--", *command], capture_output=True, text=True, timeout=120)


@pytest.fixture
def installed_command():
    path = shutil.which("robotiq-mcp", path=str(Path(sys.executable).parent))
    assert path is not None, "robotiq-mcp is not installed in this environment"
    return path


def test_the_script_accepts_the_installed_server_and_says_the_gripper_is_simulated(installed_command):
    done = smoke(installed_command)

    assert done.returncode == 0, done.stderr
    assert "simulated" in done.stdout


def test_the_script_fails_and_shows_what_the_command_wrote_when_the_command_dies():
    done = smoke(sys.executable, "-c", "import sys; print('boom', file=sys.stderr); sys.exit(3)")

    assert done.returncode == 1
    assert "boom" in done.stderr
    assert "exit code 3" in done.stderr


def test_the_script_fails_when_the_command_is_not_an_mcp_server():
    done = smoke(sys.executable, "-c", "print('hello')")

    assert done.returncode == 1
    assert "not valid JSON-RPC" in done.stderr
    assert "hello" in done.stderr


def test_the_script_fails_when_the_command_does_not_exist():
    done = smoke("robotiq-mcp-does-not-exist")

    assert done.returncode == 1
    assert "robotiq-mcp-does-not-exist" in done.stderr
