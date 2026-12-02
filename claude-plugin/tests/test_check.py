from __future__ import annotations

import contextlib
import io
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import check

REPOSITORY = Path(__file__).resolve().parents[2]

HOSTS = ["pypi.org", "files.pythonhosted.org"]
HOSTS_TEXT = "It reaches pypi.org and files.pythonhosted.org.\n"
DESCRIPTION = "Let Claude open, close, move and read a Robotiq 2F gripper connected by USB."
MARKETPLACE = {
    "name": "robotiq-plugins",
    "description": "Robotiq plugins for Claude",
    "owner": {"name": "Robotiq"},
    "plugins": [
        {
            "name": "robotiq-connector",
            "source": "./claude-plugin/robotiq-connector",
            "description": DESCRIPTION,
        }
    ],
}
MANIFEST = {
    "name": "robotiq-connector",
    "displayName": "Robotiq Gripper Connector",
    "version": "0.1.0",
    "description": DESCRIPTION,
    "author": {"name": "Robotiq"},
    "license": "BSD-3-Clause",
    "keywords": ["robotiq", "gripper"],
    "icon": "./assets/robotiq-logo.png",
    "network": {"hosts": HOSTS},
}
SERVERS = {
    "mcpServers": {
        "gripper": {
            "command": "uvx",
            "args": ["robotiq-mcp==3.2.0"],
        }
    }
}
SKILL = "---\nname: gripper-setup\ndescription: Set up the Robotiq gripper tools.\n---\n\nCheck that uv is installed.\n"
README = f"Let Claude drive a gripper. It runs uvx robotiq-mcp==3.2.0 and nothing else. {HOSTS_TEXT}"


def png(width: int, height: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = (b"\x00" + b"\x00" * width) * height
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def update_json(path: Path, change: Callable[[Any], None]) -> None:
    data = json.loads(path.read_text())
    change(data)
    write_json(path, data)


def write_tree(root: Path) -> None:
    plugin = root / "claude-plugin" / "robotiq-connector"
    write_json(root / ".claude-plugin" / "marketplace.json", MARKETPLACE)
    write_json(plugin / ".claude-plugin" / "plugin.json", MANIFEST)
    write_json(plugin / ".mcp.json", SERVERS)
    (plugin / "assets").mkdir()
    (plugin / "assets" / "robotiq-logo.png").write_bytes(png(512, 512))
    (plugin / "skills" / "gripper-setup").mkdir(parents=True)
    (plugin / "skills" / "gripper-setup" / "SKILL.md").write_text(SKILL)
    (plugin / "README.md").write_text(README)
    (plugin / "LICENSE").write_text("BSD 3-Clause License\n")
    (root / "claude-plugin" / "PRIVACY.md").write_text(HOSTS_TEXT)


def stage(root: Path) -> None:
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, capture_output=True)


class RepositoryTest(unittest.TestCase):
    def test_the_repository_passes_every_check(self) -> None:
        self.assertEqual(check.check_repository(REPOSITORY), [])

    def test_the_validation_commands_are_exactly_these(self) -> None:
        plugin = str(REPOSITORY / "claude-plugin" / "robotiq-connector")
        self.assertEqual(
            check.claude_commands(REPOSITORY),
            [
                ["claude", "plugin", "validate", "--profile", "directory", "--strict", plugin],
                ["claude", "plugin", "validate", "--strict", str(REPOSITORY)],
            ],
        )


class MainTest(unittest.TestCase):
    PASS = [sys.executable, "-c", "pass"]
    FAIL = [sys.executable, "-c", "raise SystemExit(1)"]

    def run_main(self, findings: list[check.Finding], commands: list[list[str]]) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(check, "check_repository", return_value=findings))
            stack.enter_context(mock.patch.object(check, "claude_commands", return_value=commands))
            stack.enter_context(contextlib.redirect_stdout(output))
            return check.main(), output.getvalue()

    def test_a_clean_repository_and_passing_validations_exit_zero(self) -> None:
        self.assertEqual(self.run_main([], [self.PASS, self.PASS])[0], 0)

    def test_a_finding_fails_the_run_and_is_printed(self) -> None:
        code, output = self.run_main([check.Finding("launcher", "bad")], [self.PASS, self.PASS])
        self.assertEqual((code, output), (1, "launcher: bad\n"))

    def test_either_validation_failing_fails_the_run(self) -> None:
        for label, commands in {"first": [self.FAIL, self.PASS], "second": [self.PASS, self.FAIL]}.items():
            with self.subTest(label):
                self.assertEqual(self.run_main([], commands)[0], 1)

    def test_a_missing_claude_command_fails_the_run(self) -> None:
        code, output = self.run_main([], [["no-such-command-anywhere"]])
        self.assertEqual(code, 1)
        self.assertIn("claude is not installed", output)

    def test_the_checks_run_on_the_repository_root(self) -> None:
        with (
            mock.patch.object(check, "check_repository", return_value=[]) as checked,
            mock.patch.object(check, "claude_commands", return_value=[]),
        ):
            check.main()
        checked.assert_called_once_with(REPOSITORY)


class CheckTest(unittest.TestCase):
    def build(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.plugin = self.root / "claude-plugin" / "robotiq-connector"
        self.manifest = self.plugin / ".claude-plugin" / "plugin.json"
        self.servers = self.plugin / ".mcp.json"
        self.marketplace = self.root / ".claude-plugin" / "marketplace.json"
        write_tree(self.root)

    def rules(self) -> set[str]:
        return {finding.rule for finding in check.check_repository(self.root)}

    def expect(self, rule: str, mutations: dict[str, Callable[[], None]]) -> None:
        for label, mutate in mutations.items():
            with self.subTest(label):
                self.build()
                mutate()
                self.assertEqual(self.rules(), {rule})

    def set_server(self, **changes: object) -> Callable[[], None]:
        return lambda: update_json(self.servers, lambda data: data["mcpServers"]["gripper"].update(changes))

    def set_manifest(self, change: Callable[[Any], None]) -> Callable[[], None]:
        return lambda: update_json(self.manifest, change)

    def set_marketplace(self, change: Callable[[Any], None]) -> Callable[[], None]:
        return lambda: update_json(self.marketplace, change)

    def add(self, name: str, content: bytes = b"x", under: str = "plugin") -> Callable[[], None]:
        def write() -> None:
            path = (self.plugin if under == "plugin" else self.root) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

        return write

    def test_a_valid_tree_has_no_findings(self) -> None:
        self.build()
        self.assertEqual(self.rules(), set())

    def test_a_missing_file_is_reported_as_a_structure_problem(self) -> None:
        self.build()
        self.servers.unlink()
        self.assertEqual(self.rules(), {"structure"})

    def test_invalid_json_is_reported_as_a_structure_problem(self) -> None:
        self.build()
        self.manifest.write_text("{")
        self.assertEqual(self.rules(), {"structure"})


if __name__ == "__main__":
    unittest.main()
