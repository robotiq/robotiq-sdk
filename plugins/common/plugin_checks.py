# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SKILL_PATH = Path("skills/gripper-setup/SKILL.md")
VERSION_PATH = Path("VERSION")
BACKEND_PATH = Path("grippers/mcp/robotiq_mcp/backend.py")
SERVER = "gripper"
LAUNCHER = "uv"
PROJECT_FILE = "pyproject.toml"
SCRIPT_FILE = "server.py"
LOCK_FILE = "uv.lock"
PROGRAM_FILES = [PROJECT_FILE, LOCK_FILE, SCRIPT_FILE, "LICENSE", "assets/robotiq-logo.png"]
PIN = re.compile(r"robotiq-mcp==[0-9]+\.[0-9]+\.[0-9]+")
UV_FLOOR = "0.7.22"
README_FOLDER = "<plugin folder>"
PIN_IN_TEXT = re.compile(r"(?<![\w-])robotiq-mcp==[0-9][\w.+-]*")
UV_VERSION_IN_TEXT = re.compile(r"(?<![\w.])0\.\d+\.\d+(?!\.?\w)")


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def launcher_args(plugin_root: str) -> list[str]:
    return [
        "run",
        "--directory",
        plugin_root,
        "--project",
        plugin_root,
        "--frozen",
        "--isolated",
        "--no-dev",
        "--no-build",
        "--no-config",
        "--no-python-downloads",
        f"{plugin_root}/{SCRIPT_FILE}",
    ]


def launcher_command() -> str:
    words = [LAUNCHER, *launcher_args(README_FOLDER)]
    return " ".join(f'"{word}"' if README_FOLDER in word else word for word in words)


def locked_pin(project: Any) -> str | None:
    dependencies = project.get("project", {}).get("dependencies")
    if (
        isinstance(dependencies, list)
        and len(dependencies) == 1
        and isinstance(dependencies[0], str)
        and PIN.fullmatch(dependencies[0])
    ):
        return dependencies[0]
    return None


def check_pin_stated(pin: str | None, text: str | None, rule: str, name: str, required: bool = True) -> list[Finding]:
    if text is None or pin is None:
        return []
    found = {found.rstrip(".") for found in PIN_IN_TEXT.findall(text)}
    if found != {pin} and (required or found):
        return [Finding(rule, f"{name} must name {pin}, the pin of {PROJECT_FILE}, and no other version")]
    return []


def check_command_stated(text: str | None) -> list[Finding]:
    if text is not None and launcher_command() not in text:
        return [Finding("readme", f"the README must give the command of the launcher: {launcher_command()}")]
    return []


def check_uv_floor(text: str | None, name: str) -> list[Finding]:
    if text is not None and set(UV_VERSION_IN_TEXT.findall(text)) != {UV_FLOOR}:
        return [
            Finding("uv-version", f"{name} must name uv {UV_FLOOR}, the oldest uv that runs the plugin, and no other")
        ]
    return []


def safety_notice(root: Path) -> str | None:
    source = read_text(root / BACKEND_PATH)
    if source is None:
        return None
    try:
        for node in ast.parse(source).body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "SAFETY_NOTICE" for target in node.targets
            ):
                notice = ast.literal_eval(node.value)
                return notice if isinstance(notice, str) else None
    except (SyntaxError, ValueError):
        return None
    return None


def check_notice_quoted(pin: str | None, readme: str | None, root: Path) -> list[Finding]:
    version = read_text(root / VERSION_PATH)
    if readme is None or version is None or pin is None:
        return []
    if pin != f"robotiq-mcp=={version.strip()}":
        return []
    notice = safety_notice(root)
    if notice is None:
        return [Finding("notice", f"the safety notice of {pin} could not be read from {BACKEND_PATH}")]
    if " ".join(notice.split()) not in " ".join(readme.split()):
        return [Finding("notice", f"the README must quote the safety notice of {pin} as {BACKEND_PATH} holds it")]
    return []
