# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "common"))

import plugin_checks

from scripts import check, smoke_plugin

REPOSITORY = Path(__file__).resolve().parents[2]
PLUGIN = REPOSITORY / check.PLUGIN_PATH
UV_OUTPUT = "uv {version} (78d6d1134 2025-07-17)\n"
LAUNCHER = [
    "uv",
    "run",
    "--directory",
    str(PLUGIN),
    "--project",
    str(PLUGIN),
    "--frozen",
    "--isolated",
    "--no-dev",
    "--no-build",
    "--no-config",
    "--no-python-downloads",
    f"{PLUGIN}/server.py",
]
SMOKE_SCRIPT = str(REPOSITORY / "grippers" / "mcp" / "tools" / "smoke_launch.py")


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
        self.assertEqual(smoke_plugin.launcher_command(PLUGIN), LAUNCHER)

    def test_no_argument_of_the_real_launcher_keeps_the_placeholder(self) -> None:
        self.assertFalse([argument for argument in smoke_plugin.launcher_command(PLUGIN) if "${" in argument])

    def test_the_command_follows_the_file_and_not_a_copy_of_its_arguments(self) -> None:
        root = self.folder(
            {
                plugin_checks.SERVER: {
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
            {
                "before": {"command": "x", "args": []},
                plugin_checks.SERVER: {"command": "uv", "args": ["run"]},
                "after": {"command": "y", "args": []},
            },
        )
        self.assertEqual(smoke_plugin.launcher_command(root), ["uv", "run"])


class SmokeCommandTest(unittest.TestCase):
    def test_the_smoke_script_exists_where_the_command_looks_for_it(self) -> None:
        self.assertTrue(Path(smoke_plugin.smoke_command(REPOSITORY, [])[1]).is_file())

    def test_the_launcher_follows_the_double_dash(self) -> None:
        self.assertEqual(
            smoke_plugin.smoke_command(REPOSITORY, ["uv", "run", "x"]),
            [sys.executable, SMOKE_SCRIPT, "--", "uv", "run", "x"],
        )


class UvVersionTest(unittest.TestCase):
    def test_the_version_is_the_second_word_of_the_output(self) -> None:
        for output in (UV_OUTPUT.format(version="0.7.22"), "uv 0.7.22\n"):
            with (
                self.subTest(output),
                mock.patch.object(subprocess, "run", return_value=completed(stdout=output)),
            ):
                self.assertEqual(smoke_plugin.installed_uv_version(), "0.7.22")

    def test_the_version_comes_from_uv_dash_dash_version(self) -> None:
        with mock.patch.object(
            subprocess, "run", return_value=completed(stdout=UV_OUTPUT.format(version="0.7.22"))
        ) as run:
            smoke_plugin.installed_uv_version()
        run.assert_called_once_with(["uv", "--version"], check=True, capture_output=True, text=True)


class MainTest(unittest.TestCase):
    def run_main(self, argv: list[str], version: str, code: int = 0) -> tuple[int, str, mock.MagicMock]:
        output = io.StringIO()
        with (
            mock.patch.object(smoke_plugin, "installed_uv_version", return_value=version) as asked,
            mock.patch.object(subprocess, "run", return_value=completed(code)) as run,
            contextlib.redirect_stdout(output),
        ):
            result = smoke_plugin.main(argv), output.getvalue(), run
        self.asked_for_uv = asked
        return result

    def test_it_starts_the_launcher_of_the_plugin_through_the_smoke_script(self) -> None:
        _, _, run = self.run_main([], "0.13.13")
        run.assert_called_once_with([sys.executable, SMOKE_SCRIPT, "--", *LAUNCHER], check=False)

    def test_it_exits_with_the_code_of_the_smoke_script(self) -> None:
        for code in (0, 1, 3):
            with self.subTest(code):
                self.assertEqual(self.run_main([], "0.13.13", code)[0], code)

    def test_any_uv_version_is_accepted_without_the_floor_option(self) -> None:
        self.assertEqual(self.run_main([], "0.13.13")[0], 0)
        self.asked_for_uv.assert_not_called()

    def test_the_floor_option_accepts_the_floor(self) -> None:
        code, output, run = self.run_main(["--floor"], plugin_checks.UV_FLOOR)
        self.assertEqual((code, output), (0, ""))
        run.assert_called_once()

    def test_the_floor_option_refuses_another_version_and_starts_nothing(self) -> None:
        for version in ("0.13.13", "0.7.21", "0.7.23"):
            with self.subTest(version):
                code, output, run = self.run_main(["--floor"], version)
                self.assertEqual(code, 1)
                self.assertEqual(output, f"uv {version} is installed, not the floor {plugin_checks.UV_FLOOR}\n")
                run.assert_not_called()


class FloorWithoutAReadableUvTest(unittest.TestCase):
    def run_main(self, failure: BaseException) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(subprocess, "run", side_effect=failure) as run,
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = smoke_plugin.main(["--floor"])
        run.assert_called_once()
        return code, out.getvalue(), err.getvalue()

    def test_no_uv_to_run_fails_with_one_line(self) -> None:
        code, out, err = self.run_main(FileNotFoundError(2, "No such file or directory", "uv"))
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith("cannot read the version of uv: "))
        self.assertEqual(err.count("\n"), 1)

    def test_a_uv_that_fails_fails_with_one_line(self) -> None:
        code, out, err = self.run_main(subprocess.CalledProcessError(2, ["uv", "--version"]))
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith("cannot read the version of uv: "))
        self.assertEqual(err.count("\n"), 1)


@unittest.skipIf(sys.platform == "win32", "the stand-in uv is a shell script")
class RunAsTheWorkflowDoesTest(unittest.TestCase):
    def run_module(self, uv_script: str | None) -> subprocess.CompletedProcess[str]:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        if uv_script is not None:
            stand_in = Path(directory.name) / "uv"
            stand_in.write_text(uv_script, encoding="utf-8")
            stand_in.chmod(stand_in.stat().st_mode | stat.S_IEXEC)
        return subprocess.run(
            [sys.executable, "-m", "scripts.smoke_plugin", "--floor"],
            cwd=REPOSITORY / "claude-plugin",
            env={**os.environ, "PATH": directory.name},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_a_uv_that_is_not_the_floor_fails_the_floor_leg(self) -> None:
        result = self.run_module("#!/bin/sh\necho 'uv 9.9.9 (stand-in)'\n")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, f"uv 9.9.9 is installed, not the floor {plugin_checks.UV_FLOOR}\n")

    def test_no_uv_at_all_fails_the_floor_leg_without_a_traceback(self) -> None:
        result = self.run_module(None)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(result.stderr.startswith("cannot read the version of uv: "))


if __name__ == "__main__":
    unittest.main()
