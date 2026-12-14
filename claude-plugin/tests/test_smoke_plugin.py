# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import check, smoke_plugin

REPOSITORY = Path(__file__).resolve().parents[2]
PLUGIN = REPOSITORY / check.PLUGIN_PATH
UV_OUTPUT = "uv {version} (78d6d1134 2025-07-17)\n"


def completed(code: int = 0, stdout: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout=stdout)


class LauncherCommandTest(unittest.TestCase):
    def folder(self, servers: dict[str, object]) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / ".mcp.json").write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
        return root

    def test_the_command_is_the_launcher_of_the_plugin_with_its_folder_filled_in(self) -> None:
        self.assertEqual(
            smoke_plugin.launcher_command(PLUGIN),
            [check.LAUNCHER, *(argument.replace(check.PLUGIN_ROOT, str(PLUGIN)) for argument in check.LAUNCHER_ARGS)],
        )

    def test_no_argument_of_the_real_launcher_keeps_the_placeholder(self) -> None:
        self.assertFalse([argument for argument in smoke_plugin.launcher_command(PLUGIN) if "${" in argument])

    def test_the_command_follows_the_file_and_not_a_copy_of_its_arguments(self) -> None:
        root = self.folder(
            {
                check.SERVER: {
                    "command": "tool",
                    "args": [
                        "--plain",
                        check.PLUGIN_ROOT,
                        f"{check.PLUGIN_ROOT}/a b/server.py",
                        f"--at={check.PLUGIN_ROOT}",
                    ],
                }
            }
        )
        self.assertEqual(
            smoke_plugin.launcher_command(root),
            ["tool", "--plain", str(root), f"{root}/a b/server.py", f"--at={root}"],
        )

    def test_another_server_in_the_file_is_not_the_launcher(self) -> None:
        root = self.folder(
            {"other": {"command": "x", "args": []}, check.SERVER: {"command": "uv", "args": ["run"]}},
        )
        self.assertEqual(smoke_plugin.launcher_command(root), ["uv", "run"])


class SmokeCommandTest(unittest.TestCase):
    def test_the_smoke_script_exists_where_the_command_looks_for_it(self) -> None:
        self.assertTrue(Path(smoke_plugin.smoke_command(REPOSITORY, [])[1]).is_file())

    def test_the_launcher_follows_the_double_dash(self) -> None:
        self.assertEqual(
            smoke_plugin.smoke_command(REPOSITORY, ["uv", "run", "x"]),
            [
                sys.executable,
                str(REPOSITORY / "grippers" / "mcp" / "tools" / "smoke_launch.py"),
                "--",
                "uv",
                "run",
                "x",
            ],
        )


class UvVersionTest(unittest.TestCase):
    def test_the_version_is_the_second_word_of_the_output(self) -> None:
        with mock.patch.object(subprocess, "run", return_value=completed(stdout=UV_OUTPUT.format(version="0.7.22"))):
            self.assertEqual(smoke_plugin.installed_uv_version(), "0.7.22")

    def test_the_version_comes_from_uv_dash_dash_version(self) -> None:
        with mock.patch.object(
            subprocess, "run", return_value=completed(stdout=UV_OUTPUT.format(version="0.7.22"))
        ) as run:
            smoke_plugin.installed_uv_version()
        self.assertEqual(run.call_args.args[0], ["uv", "--version"])


class MainTest(unittest.TestCase):
    def run_main(self, argv: list[str], version: str, code: int = 0) -> tuple[int, str, mock.MagicMock]:
        output = io.StringIO()
        with (
            mock.patch.object(smoke_plugin, "installed_uv_version", return_value=version),
            mock.patch.object(subprocess, "run", return_value=completed(code)) as run,
            contextlib.redirect_stdout(output),
        ):
            return smoke_plugin.main(argv), output.getvalue(), run

    def test_it_starts_the_launcher_of_the_plugin_through_the_smoke_script(self) -> None:
        _, _, run = self.run_main([], "0.13.13")
        run.assert_called_once_with(
            smoke_plugin.smoke_command(REPOSITORY, smoke_plugin.launcher_command(PLUGIN)), check=False
        )

    def test_it_exits_with_the_code_of_the_smoke_script(self) -> None:
        for code in (0, 1, 3):
            with self.subTest(code):
                self.assertEqual(self.run_main([], "0.13.13", code)[0], code)

    def test_any_uv_version_is_accepted_without_the_floor_option(self) -> None:
        self.assertEqual(self.run_main([], "0.13.13")[0], 0)

    def test_the_floor_option_accepts_the_floor(self) -> None:
        code, output, run = self.run_main(["--floor"], check.UV_FLOOR)
        self.assertEqual((code, output), (0, ""))
        run.assert_called_once()

    def test_the_floor_option_refuses_another_version_and_starts_nothing(self) -> None:
        for version in ("0.13.13", "0.7.21", "0.7.23"):
            with self.subTest(version):
                code, output, run = self.run_main(["--floor"], version)
                self.assertEqual(code, 1)
                self.assertEqual(output, f"uv {version} is installed, not the floor {check.UV_FLOOR}\n")
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
