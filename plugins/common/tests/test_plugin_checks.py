# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import plugin_checks

ROOT = "${A_PLUGIN_ROOT}"
PIN = "robotiq-mcp==3.2.0"
COMMAND = (
    'uv run --directory "<plugin folder>" --project "<plugin folder>" --frozen --isolated --no-dev '
    '--no-build --no-config --no-python-downloads "<plugin folder>/server.py"'
)
NOTICE = "This is a gripper.\nKeep clear of the fingers."
BACKEND_PATH = "grippers/mcp/robotiq_mcp/backend.py"


class TreeTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, name: str, content: bytes | str = "") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path


class LauncherTest(unittest.TestCase):
    def test_the_launcher_options_are_uv_run_with_the_plugin_folder_and_the_script(self) -> None:
        self.assertEqual(
            plugin_checks.launcher_args(ROOT),
            [
                "run",
                "--directory",
                ROOT,
                "--project",
                ROOT,
                "--frozen",
                "--isolated",
                "--no-dev",
                "--no-build",
                "--no-config",
                "--no-python-downloads",
                f"{ROOT}/server.py",
            ],
        )

    def test_the_readme_command_quotes_the_words_that_hold_the_plugin_folder(self) -> None:
        self.assertEqual(
            plugin_checks.launcher_command(),
            'uv run --directory "<plugin folder>" --project "<plugin folder>" --frozen --isolated --no-dev '
            '--no-build --no-config --no-python-downloads "<plugin folder>/server.py"',
        )


class ReadTest(TreeTest):
    def test_a_file_is_read_as_text_and_one_that_cannot_be_is_none(self) -> None:
        self.write("a.txt", "hello\n")
        self.write("binary.bin", b"\xff\xfe")
        self.assertEqual(plugin_checks.read_text(self.root / "a.txt"), "hello\n")
        for name in ("binary.bin", "missing.txt", "."):
            with self.subTest(name):
                self.assertIsNone(plugin_checks.read_text(self.root / name))

    def test_json_is_loaded_and_a_file_that_is_not_json_raises(self) -> None:
        self.write("a.json", '{"a": [1, "\u00e9"]}')
        self.write("bad.json", "{")
        self.assertEqual(plugin_checks.load(self.root / "a.json"), {"a": [1, "\u00e9"]})
        with self.assertRaises(ValueError):
            plugin_checks.load(self.root / "bad.json")
        with self.assertRaises(OSError):
            plugin_checks.load(self.root / "missing.json")


class LockedPinTest(unittest.TestCase):
    def pin(self, dependencies: object) -> str | None:
        return plugin_checks.locked_pin({"project": {"dependencies": dependencies}})

    def test_the_pin_is_the_one_exact_dependency(self) -> None:
        self.assertEqual(self.pin(["robotiq-mcp==3.10.12"]), "robotiq-mcp==3.10.12")
        self.assertEqual(self.pin(["robotiq-mcp==10.12.100"]), "robotiq-mcp==10.12.100")

    def test_anything_else_is_no_pin(self) -> None:
        cases: dict[str, object] = {
            "unpinned": ["robotiq-mcp"],
            "a range": ["robotiq-mcp>=3"],
            "two parts": ["robotiq-mcp==3.2"],
            "a trailing newline": ["robotiq-mcp==3.2.0\n"],
            "a digit that is not ASCII": ["robotiq-mcp==\u0663.2.0"],
            "another package": ["other==1.0.0"],
            "a second dependency": [PIN, "other==1.0.0"],
            "no dependency": [],
            "a number": [1],
            "a table": {PIN: 1},
            "a string": PIN,
            "nothing": None,
        }
        for label, dependencies in cases.items():
            with self.subTest(label):
                self.assertIsNone(self.pin(dependencies))

    def test_a_project_without_a_project_table_has_no_pin(self) -> None:
        self.assertIsNone(plugin_checks.locked_pin({}))


class PinStatedTest(unittest.TestCase):
    MUST = [
        plugin_checks.Finding("readme", f"the README must name {PIN}, the pin of pyproject.toml, and no other version")
    ]

    def check(self, text: str | None, required: bool = True, pin: str | None = PIN) -> list[plugin_checks.Finding]:
        return plugin_checks.check_pin_stated(pin, text, "readme", "the README", required)

    def test_a_text_that_names_the_pin_and_no_other_version_is_accepted(self) -> None:
        cases = {
            "the pin": f"Run uvx {PIN} now.",
            "the pin twice": f"{PIN} and {PIN}",
            "the pin at the end of a sentence": f"Run uvx {PIN}.",
            "another package with a longer name": f"{PIN} and my-robotiq-mcp==1.0.0",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self.check(text), [])

    def test_a_pin_with_multi_digit_parts_is_accepted(self) -> None:
        self.assertEqual(self.check("robotiq-mcp==10.12.100", pin="robotiq-mcp==10.12.100"), [])

    def test_a_text_that_names_another_version_or_none_is_refused(self) -> None:
        cases = {
            "no pin": "Drive a gripper.",
            "an older pin": "robotiq-mcp==3.1.0",
            "the pin and an older one": f"{PIN} robotiq-mcp==3.1.0",
            "the pin and a version without a patch number": f"{PIN} robotiq-mcp==3.2.",
            "the pin and a release candidate": f"{PIN} robotiq-mcp==3.2.0rc1",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self.check(text), self.MUST)

    def test_a_text_that_need_not_name_the_pin_may_name_none_but_not_another_version(self) -> None:
        self.assertEqual(self.check("Check that uv is installed.", required=False), [])
        self.assertEqual(self.check("robotiq-mcp==3.1.0", required=False), self.MUST)

    def test_nothing_is_checked_without_a_text_or_a_pin(self) -> None:
        self.assertEqual(self.check(None), [])
        self.assertEqual(self.check("robotiq-mcp==3.1.0", pin=None), [])


class CommandStatedTest(unittest.TestCase):
    def test_the_command_of_the_launcher_must_be_in_the_text(self) -> None:
        self.assertEqual(plugin_checks.check_command_stated(f"Run:\n{COMMAND}\n"), [])
        self.assertEqual(plugin_checks.check_command_stated(None), [])

    def test_a_command_that_differs_is_refused(self) -> None:
        cases = {
            "no command": "uv run",
            "a dropped option": COMMAND.replace("--frozen ", ""),
            "options in another order": COMMAND.replace("--frozen --isolated", "--isolated --frozen"),
            "a folder without quotes": COMMAND.replace('"<plugin folder>"', "<plugin folder>"),
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(
                    plugin_checks.check_command_stated(text),
                    [plugin_checks.Finding("readme", f"the README must give the command of the launcher: {COMMAND}")],
                )


class UvFloorTest(unittest.TestCase):
    FLOOR = plugin_checks.UV_FLOOR

    def check(self, text: str | None) -> list[plugin_checks.Finding]:
        return plugin_checks.check_uv_floor(text, "the README")

    def test_a_text_that_names_the_floor_and_no_other_uv_version_is_accepted(self) -> None:
        cases = {
            "the floor": f"uv {self.FLOOR} or later.",
            "the floor at the end of a sentence": f"Needs uv {self.FLOOR}.",
            "the versions of other programs": f"uv {self.FLOOR}. Claude Code 2.1.246 runs Python 3.12.10, plugin 1.0.1 "
            "and 10.0.1. Build 2.0.1.2 and 0.6.10.1 are other programs.",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self.check(text), [])

    def test_a_text_that_names_another_uv_version_or_none_is_refused(self) -> None:
        cases = {
            "no version": "Install uv.",
            "an older version": "uv 0.6.10",
            "the floor and an older version": f"uv {self.FLOOR} and uv 0.6.10",
            "the floor and a newer one": f"uv {self.FLOOR} and uv 0.13.13",
        }
        message = f"the README must name uv {self.FLOOR}, the oldest uv that runs the plugin, and no other"
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self.check(text), [plugin_checks.Finding("uv-version", message)])

    def test_no_text_is_no_finding(self) -> None:
        self.assertEqual(self.check(None), [])


class NoticeTest(TreeTest):
    def backend(self, source: str | None) -> None:
        (self.root / BACKEND_PATH).unlink(missing_ok=True)
        if source is not None:
            self.write(BACKEND_PATH, source)

    def setUp(self) -> None:
        super().setUp()
        self.write("VERSION", "3.2.0\n")
        self.backend(f"SAFETY_NOTICE = {NOTICE!r}\n")

    def check(self, readme: str | None = f"> {NOTICE}\n", pin: str | None = PIN) -> list[plugin_checks.Finding]:
        return plugin_checks.check_notice_quoted(pin, readme, self.root)

    def test_the_readme_quotes_the_notice_with_any_spacing(self) -> None:
        self.assertEqual(self.check(), [])
        self.assertEqual(self.check("This is  a gripper. Keep clear\nof the   fingers."), [])

    def test_the_spacing_of_the_notice_in_the_backend_does_not_matter_either(self) -> None:
        self.backend('SAFETY_NOTICE = "This  is a gripper.\\n\\nKeep clear of the fingers."\n')
        self.assertEqual(self.check("This is a gripper. Keep clear of the fingers."), [])

    def test_a_readme_without_the_notice_is_refused(self) -> None:
        message = f"the README must quote the safety notice of {PIN} as {BACKEND_PATH} holds it"
        cases = {"another text": "Be careful.", "a changed word": NOTICE.replace("fingers", "hands")}
        for label, readme in cases.items():
            with self.subTest(label):
                self.assertEqual(self.check(readme), [plugin_checks.Finding("notice", message)])

    def test_a_notice_that_cannot_be_read_from_the_backend_is_reported(self) -> None:
        sources = {
            "no backend file": None,
            "a backend without the notice": "OTHER = 'x'\n",
            "a backend that does not parse": "SAFETY_NOTICE = (\n",
            "a notice that is not a string": "SAFETY_NOTICE = 3\n",
            "a notice built at run time": 'SAFETY_NOTICE = "a" + str(1)\n',
        }
        message = f"the safety notice of {PIN} could not be read from {BACKEND_PATH}"
        for label, source in sources.items():
            with self.subTest(label):
                self.backend(source)
                self.assertEqual(self.check(), [plugin_checks.Finding("notice", message)])

    def test_the_notice_is_the_one_assigned_to_its_name(self) -> None:
        self.backend(f"OTHER = 'x'\nSAFETY_NOTICE = {NOTICE!r}\n")
        self.assertEqual(plugin_checks.safety_notice(self.root), NOTICE)

    def test_the_notice_is_compared_only_when_the_pin_is_the_version_of_the_repository(self) -> None:
        self.write("VERSION", "3.3.0\n")
        self.assertEqual(self.check("Be careful."), [])

    def test_nothing_is_compared_without_a_readme_a_pin_or_a_version(self) -> None:
        self.assertEqual(self.check(None), [])
        self.assertEqual(self.check("Be careful.", pin=None), [])
        (self.root / "VERSION").unlink()
        self.assertEqual(self.check("Be careful."), [])
