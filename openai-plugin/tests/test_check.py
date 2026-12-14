# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import contextlib
import io
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from collections.abc import Callable
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import check

REPOSITORY = Path(__file__).resolve().parents[2]

SHARED = {
    "pyproject.toml": (
        b'[project]\nname = "robotiq-connector"\nversion = "0.0.0"\nrequires-python = ">=3.12"\n'
        b'dependencies = ["robotiq-mcp==3.2.0"]\n'
    ),
    "uv.lock": b"version = 1\n",
    "server.py": b"from robotiq_mcp.server import main\n\nmain()\n",
    "LICENSE": b"BSD 3-Clause License\n",
}
README = "Let the model drive a gripper.\n"
SKILL = "Set up the Robotiq gripper tools.\n"


def png(width: int, height: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = (b"\x00" + b"\x00" * width) * height
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


LOGO = png(512, 512)


def write_tree(root: Path) -> None:
    claude = root / "claude-plugin" / "robotiq-connector"
    plugin = root / "openai-plugin" / "robotiq-connector"
    for folder in (claude, plugin):
        for name, content in SHARED.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(content)
        (folder / "assets").mkdir()
        (folder / "assets" / "robotiq-logo.png").write_bytes(LOGO)
    (plugin / "plugin.json").write_text("{}")
    (plugin / "mcp.json").write_text("{}")
    (plugin / "skills" / "gripper-setup").mkdir(parents=True)
    (plugin / "skills" / "gripper-setup" / "SKILL.md").write_text(SKILL)
    (plugin / "README.md").write_text(README)


class RepositoryTest(unittest.TestCase):
    def test_the_repository_passes_every_check(self) -> None:
        self.assertEqual(check.check_repository(REPOSITORY), [])


class MainTest(unittest.TestCase):
    def run_main(self, findings: list[check.Finding]) -> tuple[int, str]:
        output = io.StringIO()
        with (
            mock.patch.object(check, "check_repository", return_value=findings),
            contextlib.redirect_stdout(output),
        ):
            return check.main(), output.getvalue()

    def test_the_checks_run_on_the_repository_root(self) -> None:
        with mock.patch.object(check, "check_repository", return_value=[]) as checked:
            check.main()
        checked.assert_called_once_with(REPOSITORY)


class CheckTest(unittest.TestCase):
    def build(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.claude = self.root / "claude-plugin" / "robotiq-connector"
        self.plugin = self.root / "openai-plugin" / "robotiq-connector"
        write_tree(self.root)

    def files(self) -> list[str]:
        return sorted(
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file() or path.is_symlink()
        )

    def rules(self) -> set[str]:
        return {finding.rule for finding in check.check_repository(self.root, self.files())}

    def expect(self, rule: str, mutations: dict[str, Callable[[], None]]) -> None:
        for label, mutate in mutations.items():
            with self.subTest(label):
                self.build()
                mutate()
                self.assertEqual(self.rules(), {rule})

    def write(self, path: str, content: bytes | str, under: str = "plugin") -> Callable[[], None]:
        def apply() -> None:
            target = {"plugin": self.plugin, "claude": self.claude, "root": self.root}[under] / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content if isinstance(content, bytes) else content.encode())

        return apply

    def test_a_valid_tree_has_no_findings(self) -> None:
        self.build()
        self.assertEqual(self.rules(), set())

    def test_the_program_files_are_the_ones_of_the_other_plugin(self) -> None:
        self.expect(
            "shared",
            {
                "another project file": self.write("pyproject.toml", SHARED["pyproject.toml"] + b"\n"),
                "another lock": self.write("uv.lock", b"version = 2\n"),
                "another script": self.write("server.py", b"print(1)\n"),
                "another licence": self.write("LICENSE", b"MIT\n"),
                "another logo": self.write("assets/robotiq-logo.png", png(1024, 1024)),
                "a changed lock in the other plugin": self.write("uv.lock", b"version = 2\n", under="claude"),
            },
        )

    def test_a_program_file_missing_from_the_other_plugin_is_reported(self) -> None:
        self.build()
        (self.claude / "uv.lock").unlink()
        self.assertEqual(self.rules(), {"shared"})

    def test_the_plugin_folder_holds_exactly_the_allowed_files(self) -> None:
        self.expect(
            "files",
            {
                "an extra file": self.write("notes.txt", "x"),
                "a claude manifest": self.write(".claude-plugin/plugin.json", "{}"),
                "a claude servers file": self.write(".mcp.json", "{}"),
                "an extra asset": self.write("assets/other.png", LOGO),
                "an extra skill": self.write("skills/other/SKILL.md", SKILL),
                "no readme": lambda: (self.plugin / "README.md").unlink(),
                "no skill": lambda: (self.plugin / "skills" / "gripper-setup" / "SKILL.md").unlink(),
                "no licence": lambda: (self.plugin / "LICENSE").unlink(),
            },
        )

    def test_a_symbolic_link_is_refused(self) -> None:
        self.build()
        (self.root / "readme-copy.md").write_text(README)
        (self.plugin / "README.md").unlink()
        (self.plugin / "README.md").symlink_to(self.root / "readme-copy.md")
        self.assertEqual(self.rules(), {"files"})

    def test_a_file_that_is_binary_or_large_is_refused(self) -> None:
        self.expect(
            "files",
            {
                "binary readme": self.write("README.md", b"\xff\xfe\x00\x01"),
                "large readme": self.write("README.md", README + "x" * 256 * 1024),
            },
        )

    def test_no_file_holds_a_credential(self) -> None:
        self.build()
        self.write("README.md", README + "AKIA" + "A" * 16)()
        self.assertEqual(self.rules(), {"secrets"})

    def test_the_command_line_exits_with_the_status_of_the_findings(self) -> None:
        self.build()
        for folder in ("openai-plugin", "claude-plugin"):
            (self.root / folder / "scripts").mkdir()
            shutil.copy(REPOSITORY / folder / "scripts" / "check.py", self.root / folder / "scripts" / "check.py")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True, capture_output=True)
        script = self.root / "openai-plugin" / "scripts" / "check.py"
        clean = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
        self.assertEqual((clean.returncode, clean.stdout), (0, ""))
        (self.plugin / "notes.txt").write_text("x")
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True, capture_output=True)
        broken = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
        self.assertEqual(broken.returncode, 1)
        self.assertIn("files: notes.txt", broken.stdout)
        unknown = subprocess.run([sys.executable, str(script), "--bogus"], capture_output=True, text=True)
        self.assertEqual(unknown.returncode, 2)

    def test_a_directory_that_is_not_a_repository_is_reported_with_git_s_own_words(self) -> None:
        self.build()
        messages = [finding.message for finding in check.check_repository(self.root)]
        self.assertEqual(len(messages), 1)
        self.assertIn("git", messages[0].lower())

    def test_a_file_git_has_not_been_told_about_counts(self) -> None:
        self.build()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True, capture_output=True)
        self.write("notes.txt", "x")()
        self.assertEqual({finding.rule for finding in check.check_repository(self.root)}, {"files"})


if __name__ == "__main__":
    unittest.main()
