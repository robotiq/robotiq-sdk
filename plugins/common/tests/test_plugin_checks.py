# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import plugin_checks

ROOT = "${A_PLUGIN_ROOT}"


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
