# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PLUGIN_PATH = Path("openai-plugin/robotiq-connector")
SKILL_PATH = Path("skills/gripper-setup/SKILL.md")
SHARED_FILES = ["pyproject.toml", "uv.lock", "server.py", "LICENSE", "assets/robotiq-logo.png"]
PLUGIN_FILES = {"plugin.json", "mcp.json", "README.md", SKILL_PATH.as_posix(), *SHARED_FILES}


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str


def tracked_files(root: Path) -> list[str]:
    command = ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    listing = subprocess.run(command, capture_output=True, text=True, check=True)
    return [name for name in listing.stdout.split("\0") if name]


def check_files(root: Path, tracked: list[str]) -> list[Finding]:
    prefix = f"{PLUGIN_PATH.as_posix()}/"
    inside = {name[len(prefix) :] for name in tracked if name.startswith(prefix)}
    findings = [
        Finding("files", f"{name} is not allowed in the plugin folder") for name in sorted(inside - PLUGIN_FILES)
    ]
    findings += [Finding("files", f"{name} is missing or not tracked by git") for name in sorted(PLUGIN_FILES - inside)]
    return findings


def check_repository(root: Path, tracked: list[str] | None = None) -> list[Finding]:
    try:
        files = tracked_files(root) if tracked is None else tracked
    except subprocess.CalledProcessError as error:
        return [Finding("structure", (error.stderr or "").strip() or str(error))]
    return [
        *check_files(root, files),
    ]


def main(argv: Sequence[str] = ()) -> int:
    parser = argparse.ArgumentParser(description="Check the OpenAI plugin's files.")
    parser.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    findings = check_repository(root)
    for finding in findings:
        print(f"{finding.rule}: {finding.message}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
