# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import check

REPOSITORY = Path(__file__).resolve().parents[2]

SKILL = "Set up the Robotiq gripper tools.\n"


def write_tree(root: Path) -> None:
    plugin = root / "openai-plugin" / "robotiq-connector"
    for name in check.PLUGIN_FILES:
        (plugin / name).parent.mkdir(parents=True, exist_ok=True)
        (plugin / name).write_text("x")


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

    def test_a_clean_repository_exits_zero(self) -> None:
        self.assertEqual(self.run_main([]), (0, ""))

    def test_a_finding_fails_the_run_and_is_printed(self) -> None:
        self.assertEqual(self.run_main([check.Finding("launcher", "bad")]), (1, "launcher: bad\n"))

    def test_the_checks_run_on_the_repository_root(self) -> None:
        with mock.patch.object(check, "check_repository", return_value=[]) as checked:
            check.main()
        checked.assert_called_once_with(REPOSITORY)


class CheckTest(unittest.TestCase):
    def build(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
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
            target = {"plugin": self.plugin, "root": self.root}[under] / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content if isinstance(content, bytes) else content.encode())

        return apply

    def test_a_valid_tree_has_no_findings(self) -> None:
        self.build()
        self.assertEqual(self.rules(), set())

    def test_the_plugin_folder_holds_exactly_the_allowed_files(self) -> None:
        self.expect(
            "files",
            {
                "an extra file": self.write("notes.txt", "x"),
                "a claude manifest": self.write(".claude-plugin/plugin.json", "{}"),
                "a claude servers file": self.write(".mcp.json", "{}"),
                "an extra asset": self.write("assets/other.png", "x"),
                "an extra skill": self.write("skills/other/SKILL.md", SKILL),
                "no readme": lambda: (self.plugin / "README.md").unlink(),
                "no skill": lambda: (self.plugin / "skills" / "gripper-setup" / "SKILL.md").unlink(),
            },
        )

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
