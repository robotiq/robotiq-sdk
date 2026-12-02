from __future__ import annotations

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
