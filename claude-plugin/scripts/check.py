from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PLUGIN_PATH = Path("claude-plugin/robotiq-connector")


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def check_repository(root: Path) -> list[Finding]:
    plugin = root / PLUGIN_PATH
    try:
        load(plugin / ".claude-plugin" / "plugin.json")
        load(plugin / ".mcp.json")
    except (OSError, ValueError) as error:
        return [Finding("structure", str(error))]
    return []


def claude_commands(root: Path) -> list[list[str]]:
    return [
        ["claude", "plugin", "validate", "--profile", "directory", "--strict", str(root / PLUGIN_PATH)],
        ["claude", "plugin", "validate", "--strict", str(root)],
    ]


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    failed = False
    for finding in check_repository(root):
        print(f"{finding.rule}: {finding.message}")
        failed = True
    for command in claude_commands(root):
        try:
            failed = subprocess.run(command, check=False).returncode != 0 or failed
        except FileNotFoundError:
            print("claude is not installed: it is needed to run the directory validation")
            return 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
