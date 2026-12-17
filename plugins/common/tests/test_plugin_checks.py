# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import struct
import subprocess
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
SIGNATURE = b"\x89PNG\r\n\x1a\n"


def png(width: int, height: int, size: int = 0) -> bytes:
    header = SIGNATURE + b"\x00\x00\x00\rIHDR" + struct.pack(">II", width, height)
    return header + b"\x00" * max(0, size - len(header))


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

    def git(self, *arguments: str) -> None:
        subprocess.run(["git", "-C", str(self.root), *arguments], check=True, capture_output=True)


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


class PngTest(TreeTest):
    SIZES = range(48, 4097)

    def check(self, content: bytes) -> list[plugin_checks.Finding]:
        return plugin_checks.check_png(self.write("logo.png", content), "the logo", self.SIZES)

    def test_a_square_png_inside_the_sizes_is_accepted_on_both_ends(self) -> None:
        for size in (48, 512, 4096):
            with self.subTest(size):
                self.assertEqual(self.check(png(size, size)), [])

    def test_a_png_that_is_not_square_or_out_of_the_sizes_is_refused_with_the_sizes_in_the_message(self) -> None:
        for width, height in ((512, 256), (47, 47), (4097, 4097)):
            with self.subTest((width, height)):
                self.assertEqual(
                    self.check(png(width, height)),
                    [
                        plugin_checks.Finding(
                            "icon", f"the logo is {width}x{height}: it must be square, 48 to 4096 pixels"
                        )
                    ],
                )

    def test_a_file_that_is_not_a_whole_png_is_refused(self) -> None:
        wrong = {
            "text": b"not a png",
            "no header": SIGNATURE,
            "short header": png(512, 512)[:23],
            "a size where a header should be": b"x" * 16 + struct.pack(">II", 512, 512) + b"x" * 8,
        }
        for label, content in wrong.items():
            with self.subTest(label):
                self.assertEqual(self.check(content), [plugin_checks.Finding("icon", "the logo is not a PNG")])

    def test_a_missing_file_is_reported(self) -> None:
        findings = plugin_checks.check_png(self.root / "none.png", "the logo", self.SIZES)
        self.assertEqual(findings, [plugin_checks.Finding("icon", "the logo does not exist")])

    def test_a_path_with_a_nul_character_is_reported_as_a_missing_file(self) -> None:
        findings = plugin_checks.check_png(self.root / "a\0b.png", "the logo", self.SIZES)
        self.assertEqual(findings, [plugin_checks.Finding("icon", "the logo does not exist")])


class FileContentTest(TreeTest):
    def check(self, name: str, content: bytes | str) -> list[plugin_checks.Finding]:
        return plugin_checks.check_file(self.write(name, content), name)

    def test_a_text_file_is_accepted_below_256_kib_and_refused_from_256_kib(self) -> None:
        self.assertEqual(self.check("a.txt", b"x" * (256 * 1024 - 1)), [])
        self.assertEqual(
            self.check("b.txt", b"x" * (256 * 1024)), [plugin_checks.Finding("files", "b.txt is 256 KiB or more")]
        )

    def test_a_file_that_holds_a_credential_is_refused(self) -> None:
        credentials = {
            "an Anthropic key": "sk-ant-" + "a" * 36,
            "an Anthropic key with hyphens": "sk-ant-api03-" + "a" * 40,
            "an AWS key": "AKIA" + "A" * 16,
            **{f"a GitHub token gh{kind}_": f"gh{kind}_" + "a" * 36 for kind in "pousr"},
        }
        for label, credential in credentials.items():
            with self.subTest(label):
                self.assertEqual(
                    self.check("a.txt", f"key {credential}\n"),
                    [plugin_checks.Finding("secrets", "a.txt holds what looks like a credential")],
                )

    def test_a_file_that_is_tracked_but_missing_is_reported(self) -> None:
        self.assertEqual(
            plugin_checks.check_file(self.root / "gone.txt", "gone.txt"),
            [plugin_checks.Finding("files", "gone.txt is tracked but missing from the working tree")],
        )

    def test_a_symbolic_link_is_refused_even_when_it_is_a_png(self) -> None:
        target = self.write("real.png", b"\x89PNG")
        (self.root / "logo.png").symlink_to(target)
        self.assertEqual(
            plugin_checks.check_file(self.root / "logo.png", "logo.png"),
            [plugin_checks.Finding("files", "logo.png is a symbolic link")],
        )

    def test_a_png_is_not_read_as_text_but_another_binary_file_is_refused(self) -> None:
        self.assertEqual(self.check("logo.png", b"\xff\xfe\x00"), [])
        self.assertEqual(
            self.check("logo.bin", b"\xff\xfe\x00"), [plugin_checks.Finding("files", "logo.bin is a binary file")]
        )


class FilesTest(TreeTest):
    FOLDER = Path("a/plugin")

    def check(self, tracked: list[str], allowed: set[str]) -> set[str]:
        return {finding.message for finding in plugin_checks.check_files(self.root, tracked, self.FOLDER, allowed)}

    def test_the_folder_holds_the_allowed_files_and_no_other(self) -> None:
        self.write("a/plugin/README.md")
        self.write("a/plugin/extra.txt", b"\xff")
        self.assertEqual(
            self.check(["a/plugin/README.md", "a/plugin/extra.txt"], {"README.md", "LICENSE"}),
            {"extra.txt is not allowed in the plugin folder", "LICENSE is missing or not tracked by git"},
        )

    def test_files_outside_the_folder_are_not_the_folders_business(self) -> None:
        self.write("a/plugin/README.md")
        self.write("a/other/README.md")
        self.write("a/plugin-other/notes.txt")
        tracked = ["a/plugin/README.md", "a/other/README.md", "a/plugin-other/notes.txt"]
        self.assertEqual(self.check(tracked, {"README.md"}), set())

    def test_each_allowed_file_is_read_for_what_a_plugin_must_not_hold(self) -> None:
        self.write("a/plugin/README.md", b"\xff")
        self.write("a/plugin/link.md")
        (self.root / "a/plugin/link.md").unlink()
        (self.root / "a/plugin/link.md").symlink_to(self.root / "a/plugin/README.md")
        self.assertEqual(
            self.check(["a/plugin/README.md", "a/plugin/link.md"], {"README.md", "link.md"}),
            {"README.md is a binary file", "link.md is a symbolic link"},
        )

    def test_the_git_attributes_are_not_part_of_the_files_of_a_folder(self) -> None:
        self.write("a/plugin/README.md")
        self.write(".gitattributes", "*.md filter=lfs\n")
        self.assertEqual(self.check(["a/plugin/README.md", ".gitattributes"], {"README.md"}), set())

    def test_a_git_attributes_file_anywhere_in_the_tree_is_read(self) -> None:
        self.write("deep/er/.gitattributes", "*.md filter=lfs\n")
        self.assertEqual(
            plugin_checks.check_attributes(self.root, ["deep/er/.gitattributes"]),
            [
                plugin_checks.Finding(
                    "files",
                    "deep/er/.gitattributes must not set export-ignore, export-subst, filter, ident or "
                    "working-tree-encoding",
                )
            ],
        )

    def test_git_attributes_that_change_no_content_are_accepted(self) -> None:
        self.write(".gitattributes", "# filter=lfs\n*.bat text eol=crlf\n")
        self.assertEqual(plugin_checks.check_attributes(self.root, [".gitattributes"]), [])

    def test_each_refused_attribute_is_found_whatever_its_form(self) -> None:
        finding = plugin_checks.Finding(
            "files",
            ".gitattributes must not set export-ignore, export-subst, filter, ident or working-tree-encoding",
        )
        for line in (
            "*.md filter=lfs",
            "*.md -filter",
            "*.md !filter",
            "*.md filter",
            "filter=lfs",
            "*.md text export-ignore",
            "*.md export-subst",
            "*.md ident",
            "*.md working-tree-encoding=UTF-16",
        ):
            with self.subTest(line):
                self.write(".gitattributes", f"*.txt text\n{line}\n")
                self.assertEqual(plugin_checks.check_attributes(self.root, [".gitattributes"]), [finding])

    def test_a_comment_or_a_longer_name_is_not_a_refused_attribute(self) -> None:
        for line in ("# *.md filter=lfs", "   # *.md filter=lfs", "*.md filtered", "*.md prefilter", "*.md identity=1"):
            with self.subTest(line):
                self.write(".gitattributes", f"{line}\n")
                self.assertEqual(plugin_checks.check_attributes(self.root, [".gitattributes"]), [])

    def test_only_files_named_git_attributes_are_read(self) -> None:
        self.write("notes.txt", "*.md filter=lfs\n")
        self.write("x.gitattributes", "*.md filter=lfs\n")
        self.assertEqual(plugin_checks.check_attributes(self.root, ["notes.txt", "x.gitattributes"]), [])

    def test_a_git_attributes_file_that_cannot_be_read_is_reported(self) -> None:
        self.write("binary/.gitattributes", b"\xff\xfe\x00")
        self.assertEqual(
            plugin_checks.check_attributes(self.root, ["binary/.gitattributes", "gone/.gitattributes"]),
            [
                plugin_checks.Finding("files", "binary/.gitattributes cannot be read as text"),
                plugin_checks.Finding("files", "gone/.gitattributes cannot be read as text"),
            ],
        )


class TrackedFilesTest(TreeTest):
    def test_the_files_git_knows_or_could_add_are_listed_and_the_ignored_ones_are_not(self) -> None:
        self.git("init", "-q")
        self.write(".gitignore", "ignored.txt\n")
        self.write("tracked.txt")
        self.write("ignored.txt")
        self.git("add", "tracked.txt")
        self.write("new.txt")
        self.assertEqual(sorted(plugin_checks.tracked_files(self.root)), [".gitignore", "new.txt", "tracked.txt"])

    def test_a_folder_that_is_not_a_repository_raises_with_the_error_of_git(self) -> None:
        with self.assertRaises(subprocess.CalledProcessError) as raised:
            plugin_checks.tracked_files(self.root)
        self.assertIn("not a git repository", raised.exception.stderr)


class HostsTest(unittest.TestCase):
    def test_a_host_is_named_when_the_text_holds_the_whole_name(self) -> None:
        for text in ("a.com", "It reaches a.com.", "(a.com)", "a.com, b.org", "https://a.com/path", "a.com.\n"):
            with self.subTest(text):
                self.assertEqual(plugin_checks.check_stated_hosts(["a.com"], {"the README": text}), [])

    def test_a_host_is_not_named_by_a_longer_name_that_holds_it(self) -> None:
        for text in ("x.a.com", "evil-a.com", "a.company", "a.com-x", "a.com.evil.org", "no host"):
            with self.subTest(text):
                self.assertEqual(
                    plugin_checks.check_stated_hosts(["a.com"], {"the README": text}),
                    [plugin_checks.Finding("hosts", "a.com is reached by the plugin but not named in the README")],
                )

    def test_a_dot_in_a_host_is_not_a_wildcard(self) -> None:
        self.assertEqual(
            plugin_checks.check_stated_hosts(["a.com"], {"the README": "abcom"}),
            [plugin_checks.Finding("hosts", "a.com is reached by the plugin but not named in the README")],
        )

    def test_every_text_is_read_and_a_text_that_is_missing_is_skipped(self) -> None:
        findings = plugin_checks.check_stated_hosts(
            ["a.com", "b.org"], {"the README": "a.com b.org", "PRIVACY.md": "a.com", "the skill": None}
        )
        self.assertEqual(
            findings, [plugin_checks.Finding("hosts", "b.org is reached by the plugin but not named in PRIVACY.md")]
        )

    def test_the_host_of_the_wheels_is_one_of_the_hosts(self) -> None:
        self.assertIn(plugin_checks.WHEEL_HOSTNAME, plugin_checks.HOSTS)
