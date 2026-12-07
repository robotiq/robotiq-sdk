#!/usr/bin/env python3
"""Tests for check_wheel.py: run with `python3 test_check_wheel.py`."""

import contextlib
import io
import pathlib
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_wheel as cw  # noqa: E402

DIST = "robotiq_mcp-3.2.0.dist-info"
GOOD = [
    "robotiq_mcp/__init__.py",
    "robotiq_mcp/server.py",
    "robotiq_mcp/_core.abi3.so",
    "robotiq_mcp/_core.pyi",
    f"{DIST}/licenses/LICENSE",
    f"{DIST}/licenses/licenses/grippers-sdk-LICENSE",
    f"{DIST}/licenses/licenses/nanobind-LICENSE",
    f"{DIST}/licenses/licenses/nanomodbus-LICENSE",
    f"{DIST}/licenses/licenses/robin-map-LICENSE",
]
SDK_LICENCE = "BSD 3-Clause License\n\nCopyright (c) 2026, ROBOTIQ\nCopyright (c) 2023, PickNik, Inc.\n"
METADATA = (
    "License-Expression: BSD-3-Clause AND MIT\nProject-URL: Homepage, x\nProject-URL: Issues, y\n"
    "Author-Email: Robotiq <a@b>\n"
)


class Problems(unittest.TestCase):
    def test_a_complete_wheel_has_none(self):
        self.assertEqual([], cw.problems(GOOD, METADATA))

    def test_a_windows_stable_abi_module_counts(self):
        names = [n.replace("_core.abi3.so", "_core.pyd") for n in GOOD]
        self.assertEqual([], cw.problems(names, METADATA))

    def test_a_version_specific_module_is_refused(self):
        for module in ("_core.cpython-312-darwin.so", "_core.cp312-win_amd64.pyd"):
            names = [n.replace("_core.abi3.so", module) for n in GOOD]
            self.assertEqual(1, len(cw.problems(names, METADATA)), module)

    def test_a_module_with_no_abi_suffix_is_refused(self):
        names = [n.replace("_core.abi3.so", "_core.so") for n in GOOD]
        self.assertEqual(1, len(cw.problems(names, METADATA)))

    def test_every_required_licence_is_named_when_missing(self):
        for name in cw.LICENCES:
            with self.subTest(name):
                names = [n for n in GOOD if not n.endswith(f"/{name}")]
                found = cw.problems(names, METADATA)
                self.assertEqual(1, len(found))
                self.assertIn(name, found[0])

    def test_a_wheel_without_the_licence_of_the_sdk_is_refused(self):
        found = cw.problems([n for n in GOOD if not n.endswith("/grippers-sdk-LICENSE")], METADATA)
        self.assertEqual(1, len(found))
        self.assertIn("grippers-sdk-LICENSE", found[0])

    def test_a_wheel_without_the_server_is_refused(self):
        found = cw.problems([n for n in GOOD if n != "robotiq_mcp/server.py"], METADATA)
        self.assertEqual(1, len(found))
        self.assertIn("server.py", found[0])

    def test_the_package_files_a_wheel_needs_are_the_package_and_its_stubs(self):
        self.assertEqual({"__init__.py", "server.py", "_core.pyi"}, set(cw.PACKAGE_FILES))

    def test_every_required_package_file_is_named_when_missing(self):
        for name in cw.PACKAGE_FILES:
            with self.subTest(name):
                names = [n for n in GOOD if n != f"robotiq_mcp/{name}"]
                found = cw.problems(names, METADATA)
                self.assertEqual(1, len(found))
                self.assertIn(name, found[0])

    def test_every_required_metadata_line_is_named_when_missing(self):
        for line in cw.METADATA:
            with self.subTest(line):
                found = cw.problems(GOOD, METADATA.replace(line, ""))
                self.assertEqual(1, len(found))
                self.assertIn(line, found[0])

    def test_a_licence_expression_that_only_starts_right_is_refused(self):
        found = cw.problems(GOOD, METADATA.replace("BSD-3-Clause AND MIT", "BSD-3-Clause"))
        self.assertEqual(1, len(found))


class Notice(unittest.TestCase):
    def test_the_licence_of_the_sdk_with_the_picknik_notice_passes(self):
        self.assertEqual([], cw.notice_problems(SDK_LICENCE))

    def test_a_licence_of_the_sdk_without_the_picknik_notice_is_refused(self):
        found = cw.notice_problems(SDK_LICENCE.replace("PickNik, Inc.", ""))
        self.assertEqual(1, len(found))
        self.assertIn("grippers-sdk-LICENSE", found[0])
        self.assertIn("PickNik", found[0])

    def test_a_missing_licence_of_the_sdk_is_left_to_the_licence_check(self):
        self.assertEqual([], cw.notice_problems(None))


class Tag(unittest.TestCase):
    def test_the_stable_abi_tag_passes_on_any_platform(self):
        for platform in ("linux_x86_64", "manylinux_2_28_x86_64", "macosx_11_0_arm64", "win_amd64"):
            self.assertEqual([], cw.tag_problems(f"robotiq_mcp-3.2.0-cp312-abi3-{platform}.whl"))

    def test_a_version_specific_or_untagged_wheel_is_refused(self):
        for name in ("robotiq_mcp-3.2.0-cp312-cp312-linux_x86_64.whl", "robotiq_mcp-3.2.0-py3-none-any.whl"):
            self.assertEqual(1, len(cw.tag_problems(name)), name)


class Runtime(unittest.TestCase):
    WINDOWS = "robotiq_mcp-3.2.0-cp312-abi3-win_amd64.whl"
    VENDORED = "robotiq_mcp.libs/msvcp140-0123abcd.dll"

    def test_a_windows_wheel_that_carries_the_cpp_runtime_passes(self):
        self.assertEqual([], cw.runtime_problems(self.WINDOWS, [*GOOD, self.VENDORED]))

    def test_a_windows_wheel_without_the_cpp_runtime_is_refused(self):
        found = cw.runtime_problems(self.WINDOWS, GOOD)
        self.assertEqual(1, len(found))
        self.assertIn("msvcp140", found[0])

    def test_the_runtime_of_another_package_does_not_count(self):
        self.assertEqual(1, len(cw.runtime_problems(self.WINDOWS, [*GOOD, "other.libs/msvcp140-0123abcd.dll"])))

    def test_the_other_platforms_need_no_cpp_runtime(self):
        for platform in ("manylinux_2_28_x86_64", "macosx_11_0_arm64", "macosx_11_0_x86_64"):
            self.assertEqual([], cw.runtime_problems(f"robotiq_mcp-3.2.0-cp312-abi3-{platform}.whl", GOOD))


class Main(unittest.TestCase):
    def wheel(
        self, directory, names, metadata, filename="robotiq_mcp-3.2.0-cp312-abi3-linux_x86_64.whl", sdk_licence=SDK_LICENCE
    ):
        path = pathlib.Path(directory) / filename
        with zipfile.ZipFile(path, "w") as archive:
            for name in names:
                archive.writestr(name, sdk_licence if name.endswith("/grippers-sdk-LICENSE") else "")
            archive.writestr(f"{DIST}/METADATA", metadata)
        return str(path)

    def test_a_complete_wheel_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(0, cw.main([self.wheel(tmp, GOOD, METADATA)]))

    def test_an_incomplete_wheel_exits_one_and_names_the_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.wheel(tmp, [n for n in GOOD if "robin-map" not in n], METADATA)
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                status = cw.main([path])
        self.assertEqual(1, status)
        self.assertIn("robin-map-LICENSE", captured.getvalue())

    def test_a_wheel_whose_sdk_licence_lacks_the_picknik_notice_exits_one_and_names_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.wheel(tmp, GOOD, METADATA, sdk_licence="Copyright (c) 2026, Robotiq\n")
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                status = cw.main([path])
        self.assertEqual(1, status)
        self.assertIn("PickNik", captured.getvalue())

    def test_a_wheel_tagged_for_one_python_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.wheel(tmp, GOOD, METADATA, "robotiq_mcp-3.2.0-cp312-cp312-linux_x86_64.whl")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(1, cw.main([path]))

    def test_a_windows_wheel_without_the_cpp_runtime_exits_one_and_names_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.wheel(tmp, GOOD, METADATA, Runtime.WINDOWS)
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                status = cw.main([path])
        self.assertEqual(1, status)
        self.assertIn("msvcp140", captured.getvalue())

    def test_one_bad_wheel_among_several_fails_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = self.wheel(tmp, GOOD, METADATA)
            bad_directory = pathlib.Path(tmp) / "bad"
            bad_directory.mkdir()
            bad = self.wheel(bad_directory, GOOD[:3], METADATA)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(1, cw.main([good, bad]))


if __name__ == "__main__":
    unittest.main()
