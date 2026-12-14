# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import argparse
import importlib.util
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any


def load_program_checks() -> ModuleType:
    path = Path(__file__).resolve().parents[2] / "claude-plugin" / "scripts" / "check.py"
    spec = importlib.util.spec_from_file_location("program_checks", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


program: Any = load_program_checks()

PLUGIN_PATH = Path("openai-plugin/robotiq-connector")
OTHER_PLUGIN_PATH = Path("claude-plugin/robotiq-connector")
PLUGIN_ROOT = "${PLUGIN_ROOT}"
LAUNCHER_KEYS = {"type", "command", "args"}
SERVERS_KEYS = {"$schema", "mcpServers"}
SERVERS_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
SHARED_FILES = ["pyproject.toml", "uv.lock", "server.py", "LICENSE", "assets/robotiq-logo.png"]
PLUGIN_FILES = {"plugin.json", "mcp.json", "README.md", program.SKILL_PATH.as_posix(), *SHARED_FILES}


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str


def reuse(findings: list[Any]) -> list[Finding]:
    return [Finding(finding.rule, finding.message) for finding in findings]


def launcher_args() -> list[str]:
    return [word.replace(program.PLUGIN_ROOT, PLUGIN_ROOT) for word in program.LAUNCHER_ARGS]


def check_launcher(servers: Any) -> list[Finding]:
    findings = []
    if servers.get("$schema") != SERVERS_SCHEMA:
        findings.append(Finding("launcher", f"mcp.json must name its schema, {SERVERS_SCHEMA}"))
    findings.extend(
        Finding("launcher", f"mcp.json key '{key}' is not allowed") for key in sorted(set(servers) - SERVERS_KEYS)
    )
    entries = servers.get("mcpServers", {})
    if list(entries) != [program.SERVER]:
        return [*findings, Finding("launcher", f"the only server must be named {program.SERVER}")]
    server = entries[program.SERVER]
    if (
        set(server.keys()) != LAUNCHER_KEYS
        or server["type"] != "stdio"
        or server["command"] != program.LAUNCHER
        or server["args"] != launcher_args()
    ):
        findings.append(
            Finding(
                "launcher",
                f"the server must be of type stdio and run `{program.LAUNCHER} {' '.join(launcher_args())}` only",
            )
        )
    return findings


def check_shared(root: Path) -> list[Finding]:
    findings = []
    for name in SHARED_FILES:
        ours, theirs = root / PLUGIN_PATH / name, root / OTHER_PLUGIN_PATH / name
        if not ours.is_file():
            continue
        if not theirs.is_file():
            findings.append(
                Finding("shared", f"{OTHER_PLUGIN_PATH / name} is missing: {name} must be the same in both plugins")
            )
        elif ours.read_bytes() != theirs.read_bytes():
            findings.append(Finding("shared", f"{name} must be the same in {PLUGIN_PATH} and {OTHER_PLUGIN_PATH}"))
    return findings


def check_files(root: Path, tracked: list[str]) -> list[Finding]:
    prefix = f"{PLUGIN_PATH.as_posix()}/"
    inside = {name[len(prefix) :] for name in tracked if name.startswith(prefix)}
    findings = [
        Finding("files", f"{name} is not allowed in the plugin folder") for name in sorted(inside - PLUGIN_FILES)
    ]
    findings += [Finding("files", f"{name} is missing or not tracked by git") for name in sorted(PLUGIN_FILES - inside)]
    for name in sorted(inside & PLUGIN_FILES):
        findings.extend(reuse(program.check_file(root / PLUGIN_PATH / name, name)))
    return findings


def check_repository(root: Path, tracked: list[str] | None = None) -> list[Finding]:
    plugin = root / PLUGIN_PATH
    try:
        servers = program.load(plugin / "mcp.json")
        files = program.tracked_files(root) if tracked is None else tracked
    except subprocess.CalledProcessError as error:
        return [Finding("structure", (error.stderr or "").strip() or str(error))]
    except (OSError, ValueError) as error:
        return [Finding("structure", str(error))]
    try:
        return [
            *check_launcher(servers),
            *check_shared(root),
            *check_files(root, files),
        ]
    except (AttributeError, TypeError, KeyError, ValueError) as error:
        return [Finding("structure", f"a file holds a value of the wrong type: {error}")]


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
