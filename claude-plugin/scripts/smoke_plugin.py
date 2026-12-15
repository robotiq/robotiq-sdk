# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "common"))

from plugin_checks import SERVER, UV_FLOOR, load

from scripts.check import MCP_FILE, PLUGIN_PATH, PLUGIN_ROOT

SMOKE_PATH = Path("grippers/mcp/tools/smoke_launch.py")


def launcher_command(plugin: Path) -> list[str]:
    server = load(plugin / MCP_FILE)["mcpServers"][SERVER]
    return [server["command"], *(argument.replace(PLUGIN_ROOT, str(plugin)) for argument in server["args"])]


def smoke_command(root: Path, launcher: Sequence[str]) -> list[str]:
    return [sys.executable, str(root / SMOKE_PATH), "--", *launcher]


def installed_uv_version() -> str:
    output = subprocess.run(["uv", "--version"], check=True, capture_output=True, text=True).stdout
    return output.split()[1]


def main(argv: Sequence[str] = ()) -> int:
    parser = argparse.ArgumentParser(
        description="Start the launcher of the plugin with a simulated gripper and check that the server answers."
    )
    parser.add_argument(
        "--floor", action="store_true", help="fail unless the installed uv is the oldest version the plugin supports"
    )
    options = parser.parse_args(argv)
    if options.floor:
        try:
            version = installed_uv_version()
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"cannot read the version of uv: {error}", file=sys.stderr)
            return 1
        if version != UV_FLOOR:
            print(f"uv {version} is installed, not the floor {UV_FLOOR}")
            return 1
    root = Path(__file__).resolve().parents[2]
    return subprocess.run(smoke_command(root, launcher_command(root / PLUGIN_PATH)), check=False).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
