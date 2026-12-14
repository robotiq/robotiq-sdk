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
SHARED_FILES = ["pyproject.toml", "uv.lock", "server.py", "LICENSE", "assets/robotiq-logo.png"]
PLUGIN_FILES = {"plugin.json", "mcp.json", "README.md", program.SKILL_PATH.as_posix(), *SHARED_FILES}


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str


def reuse(findings: list[Any]) -> list[Finding]:
    return [Finding(finding.rule, finding.message) for finding in findings]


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
    try:
        files = program.tracked_files(root) if tracked is None else tracked
    except subprocess.CalledProcessError as error:
        return [Finding("structure", (error.stderr or "").strip() or str(error))]
    return [
        *check_shared(root),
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
