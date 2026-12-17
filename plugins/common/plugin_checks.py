# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import ast
import json
import re
import struct
import subprocess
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
WHEEL_HOSTNAME = "files.pythonhosted.org"
HOSTS = [WHEEL_HOSTNAME, "releases.astral.sh", "astral.sh", "github.com", "release-assets.githubusercontent.com"]
PIN = re.compile(r"robotiq-mcp==[0-9]+\.[0-9]+\.[0-9]+")
UV_FLOOR = "0.7.22"
README_FOLDER = "<plugin folder>"
PIN_IN_TEXT = re.compile(r"(?<![\w-])robotiq-mcp==[0-9][\w.+-]*")
UV_VERSION_IN_TEXT = re.compile(r"(?<![\w.])0\.\d+\.\d+(?!\.?\w)")
CREDENTIAL = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}")
REFUSED_ATTRIBUTES = "export-ignore|export-subst|filter|ident|working-tree-encoding"
REFUSED_ATTRIBUTE = re.compile(rf"(?:^|\s)[-!]?(?:{REFUSED_ATTRIBUTES})(?:=|\s|$)")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
TEXT_FILE_LIMIT = 256 * 1024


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


def check_file(path: Path, relative: str) -> list[Finding]:
    if path.is_symlink():
        return [Finding("files", f"{relative} is a symbolic link")]
    if path.suffix == ".png":
        return []
    try:
        data = path.read_bytes()
    except OSError:
        return [Finding("files", f"{relative} is tracked but missing from the working tree")]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return [Finding("files", f"{relative} is a binary file")]
    findings = []
    if len(data) >= TEXT_FILE_LIMIT:
        findings.append(Finding("files", f"{relative} is 256 KiB or more"))
    if CREDENTIAL.search(text):
        findings.append(Finding("secrets", f"{relative} holds what looks like a credential"))
    return findings


def tracked_files(root: Path) -> list[str]:
    command = ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    listing = subprocess.run(command, capture_output=True, text=True, check=True)
    return [name for name in listing.stdout.split("\0") if name]


def check_attributes(root: Path, tracked: list[str]) -> list[Finding]:
    findings = []
    for name in tracked:
        if Path(name).name != ".gitattributes":
            continue
        try:
            text = (root / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            findings.append(Finding("files", f"{name} cannot be read as text"))
            continue
        if any(REFUSED_ATTRIBUTE.search(line) for line in text.splitlines() if not line.lstrip().startswith("#")):
            findings.append(
                Finding(
                    "files",
                    f"{name} must not set export-ignore, export-subst, filter, ident or working-tree-encoding",
                )
            )
    return findings


def check_files(root: Path, tracked: list[str], folder: Path, allowed: set[str]) -> list[Finding]:
    prefix = f"{folder.as_posix()}/"
    inside = {name[len(prefix) :] for name in tracked if name.startswith(prefix)}
    findings = [Finding("files", f"{name} is not allowed in the plugin folder") for name in sorted(inside - allowed)]
    findings += [Finding("files", f"{name} is missing or not tracked by git") for name in sorted(allowed - inside)]
    for name in sorted(inside & allowed):
        findings.extend(check_file(root / folder / name, name))
    return findings


def check_png(path: Path, name: str, sizes: range) -> list[Finding]:
    try:
        data = path.read_bytes()
    except (OSError, ValueError):
        return [Finding("icon", f"{name} does not exist")]
    if not data.startswith(PNG_SIGNATURE) or len(data) < 24:
        return [Finding("icon", f"{name} is not a PNG")]
    width, height = struct.unpack(">II", data[16:24])
    if width != height or width not in sizes:
        return [Finding("icon", f"{name} is {width}x{height}: it must be square, {sizes[0]} to {sizes[-1]} pixels")]
    return []


def check_stated_hosts(hosts: list[str], texts: dict[str, str | None]) -> list[Finding]:
    return [
        Finding("hosts", f"{host} is reached by the plugin but not named in {name}")
        for name, text in texts.items()
        if text is not None
        for host in hosts
        if not re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w-]|\.[\w-])", text)
    ]
