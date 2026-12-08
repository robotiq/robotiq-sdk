#!/usr/bin/env python3
"""Tests for check_wheel.py: run with `python3 test_check_wheel.py`."""

import contextlib
import io
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from unittest import mock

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
    "Version: 3.2.0\nLicense-Expression: BSD-3-Clause AND MIT\nProject-URL: Homepage, x\nProject-URL: Issues, y\n"
    "Author-Email: Robotiq <a@b>\n"
)
PY = cw.python_tag()


def wheel_name(platform="linux_x86_64", python=PY, abi="abi3", version="3.2.0"):
    return f"robotiq_mcp-{version}-{python}-{abi}-{platform}.whl"


def write_sdist(directory, version="3.2.0", pkg_info=None):
    path = pathlib.Path(directory) / f"robotiq_mcp-{version}.tar.gz"
    data = (pkg_info or f"Metadata-Version: 2.4\nName: robotiq-mcp\nVersion: {version}\n").encode()
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo(f"robotiq_mcp-{version}/PKG-INFO")
        member.size = len(data)
        archive.addfile(member, io.BytesIO(data))
    return str(path)


def write_wheel(directory, names, metadata, filename=wheel_name(), sdk_licence=SDK_LICENCE):
    path = pathlib.Path(directory) / filename
    with zipfile.ZipFile(path, "w") as archive:
        for name in names:
            archive.writestr(name, sdk_licence if name.endswith("/grippers-sdk-LICENSE") else "")
        archive.writestr(f"{DIST}/METADATA", metadata)
    return str(path)


class PythonTag(unittest.TestCase):
    def pyproject(self, directory, text):
        path = pathlib.Path(directory) / "pyproject.toml"
        path.write_text(text)
        return path

    def test_it_is_the_py_api_of_the_pyproject_it_is_given(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.pyproject(tmp, '[tool.scikit-build]\nwheel.py-api = "cp313"\n')
            self.assertEqual("cp313", cw.python_tag(path))

    def test_the_server_pyproject_names_one(self):
        self.assertTrue(cw.PYTHON_TAG.fullmatch(PY), PY)

    def test_a_pyproject_without_the_setting_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.pyproject(tmp, '[tool.scikit-build]\nwheel.packages = ["robotiq_mcp"]\n')
            with self.assertRaises(SystemExit) as raised:
                cw.python_tag(path)
        self.assertIn("py-api", str(raised.exception))

    def test_a_setting_that_is_not_a_python_tag_is_refused(self):
        for value in ("", "abi3", "3.12", "py3", "cp312x"):
            with self.subTest(value), tempfile.TemporaryDirectory() as tmp:
                path = self.pyproject(tmp, f'[tool.scikit-build]\nwheel.py-api = "{value}"\n')
                with self.assertRaises(SystemExit):
                    cw.python_tag(path)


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
            self.assertEqual([], cw.tag_problems(wheel_name(platform), PY))

    def test_a_version_specific_or_untagged_wheel_is_refused(self):
        for name in (wheel_name(abi=PY), "robotiq_mcp-3.2.0-py3-none-any.whl"):
            self.assertEqual(1, len(cw.tag_problems(name, PY)), name)

    def test_the_python_of_the_tag_is_the_one_given(self):
        self.assertEqual([], cw.tag_problems(wheel_name(python="cp399"), "cp399"))
        found = cw.tag_problems(wheel_name(python="cp312"), "cp399")
        self.assertEqual(1, len(found))
        self.assertIn("cp399-abi3", found[0])


class Runtime(unittest.TestCase):
    WINDOWS = wheel_name("win_amd64")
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
            self.assertEqual([], cw.runtime_problems(wheel_name(platform), GOOD))


class WheelSet(unittest.TestCase):
    LINUX = ("manylinux_*_x86_64",)
    MACOS = ("macosx_11_0_arm64", "macosx_11_0_x86_64")

    def test_one_wheel_for_each_platform_passes(self):
        names = [wheel_name(platform) for platform in self.MACOS]
        self.assertEqual([], cw.wheel_set_problems(names, self.MACOS, PY))

    def test_a_platform_tag_is_a_pattern(self):
        self.assertEqual([], cw.wheel_set_problems([wheel_name("manylinux_2_28_x86_64")], self.LINUX, PY))

    def test_a_missing_platform_is_named(self):
        found = cw.wheel_set_problems([wheel_name("macosx_11_0_arm64")], self.MACOS, PY)
        self.assertTrue(any("macosx_11_0_x86_64" in problem for problem in found), found)

    def test_a_wheel_nobody_asked_for_is_refused(self):
        names = [wheel_name("manylinux_2_28_x86_64"), wheel_name("musllinux_1_2_x86_64")]
        found = cw.wheel_set_problems(names, self.LINUX, PY)
        self.assertEqual(1, len(found))
        self.assertIn("expected 1 wheel", found[0])

    def test_two_wheels_for_one_platform_are_refused(self):
        names = [wheel_name("manylinux_2_28_x86_64"), wheel_name("manylinux_2_17_x86_64")]
        found = cw.wheel_set_problems(names, self.LINUX, PY)
        self.assertTrue(any("2 wheels for manylinux_*_x86_64" in problem for problem in found), found)

    def test_a_wheel_of_another_python_does_not_count(self):
        found = cw.wheel_set_problems([wheel_name("manylinux_2_28_x86_64", python="cp399")], self.LINUX, PY)
        self.assertEqual(1, len(found))
        self.assertIn(f"{PY}-abi3", found[0])


class ReleaseSet(unittest.TestCase):
    SDIST = "robotiq_mcp-3.2.0.tar.gz"
    WHEELS = [wheel_name("manylinux_2_28_x86_64"), wheel_name("win_amd64")]

    def test_the_sdist_and_the_wheels_of_the_version_pass(self):
        self.assertEqual([], cw.release_problems([self.SDIST, *self.WHEELS], "3.2.0"))

    def test_a_missing_sdist_is_named(self):
        found = cw.release_problems(self.WHEELS, "3.2.0")
        self.assertEqual(1, len(found))
        self.assertIn(self.SDIST, found[0])

    def test_a_second_copy_of_the_sdist_is_refused(self):
        found = cw.release_problems([self.SDIST, self.SDIST, *self.WHEELS], "3.2.0")
        self.assertTrue(any("2" in problem and self.SDIST in problem for problem in found), found)

    def test_no_wheel_is_refused(self):
        found = cw.release_problems([self.SDIST], "3.2.0")
        self.assertEqual(1, len(found))
        self.assertIn("no wheel", found[0])

    def test_a_wheel_of_another_version_is_named(self):
        other = wheel_name("macosx_11_0_arm64", version="3.1.0")
        found = cw.release_problems([self.SDIST, *self.WHEELS, other], "3.2.0")
        self.assertEqual(1, len(found))
        self.assertIn(other, found[0])

    def test_an_sdist_of_another_version_is_named_and_the_sdist_is_missing(self):
        other = "robotiq_mcp-3.1.0.tar.gz"
        found = cw.release_problems([other, *self.WHEELS], "3.2.0")
        self.assertEqual(2, len(found))
        self.assertTrue(any(other in problem for problem in found), found)
        self.assertTrue(any(self.SDIST in problem for problem in found), found)

    def test_a_version_that_only_starts_like_the_release_is_another_version(self):
        other = wheel_name("macosx_11_0_arm64", version="3.2.0.post1")
        found = cw.release_problems([self.SDIST, *self.WHEELS, other], "3.2.0")
        self.assertTrue(any(other in problem for problem in found), found)

    def test_a_file_that_is_neither_is_named(self):
        found = cw.release_problems([self.SDIST, *self.WHEELS, "notes.txt"], "3.2.0")
        self.assertEqual(1, len(found))
        self.assertIn("notes.txt", found[0])

    def test_the_metadata_names_the_version(self):
        self.assertEqual([], cw.version_problems(METADATA, "3.2.0"))
        found = cw.version_problems(METADATA.replace("Version: 3.2.0", "Version: 3.1.0"), "3.2.0")
        self.assertEqual(1, len(found))
        self.assertIn("3.2.0", found[0])

    def test_a_metadata_without_a_version_line_is_refused(self):
        self.assertEqual(1, len(cw.version_problems("Name: robotiq-mcp\n", "3.2.0")))

    def test_the_metadata_of_an_sdist_is_its_pkg_info(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_sdist(tmp)
            self.assertEqual([], cw.version_problems(cw.sdist_metadata(path, "3.2.0"), "3.2.0"))

    def test_an_sdist_that_cannot_be_read_or_has_no_pkg_info_has_no_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = pathlib.Path(tmp) / "empty.tar.gz"
            empty.write_bytes(b"")
            other_folder = write_sdist(tmp, version="3.1.0")
            self.assertEqual("", cw.sdist_metadata(str(empty), "3.2.0"))
            self.assertEqual("", cw.sdist_metadata(other_folder, "3.2.0"))

    def test_a_version_line_of_another_field_does_not_count(self):
        self.assertEqual(1, len(cw.version_problems("Requires-Python: >=3.12\nMetadata-Version: 3.2.0\n", "3.2.0")))


class Main(unittest.TestCase):
    wheel = staticmethod(write_wheel)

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
            path = self.wheel(tmp, GOOD, METADATA, wheel_name(abi=PY))
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(1, cw.main([path]))

    def test_the_python_tag_that_the_pyproject_names_decides(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cw, "python_tag", return_value="cp399"):
            named = self.wheel(tmp, GOOD, METADATA, wheel_name(python="cp399"))
            other = self.wheel(tmp, GOOD, METADATA, wheel_name(python="cp312"))
            self.assertEqual(0, cw.main([named]))
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(1, cw.main([other]))

    def test_the_wheels_that_a_leg_expects_exit_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [self.wheel(tmp, GOOD, METADATA, wheel_name(platform)) for platform in WheelSet.MACOS]
            self.assertEqual(0, cw.main(paths, WheelSet.MACOS))

    def test_a_leg_that_lacks_a_wheel_exits_one_and_names_the_platform(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.wheel(tmp, GOOD, METADATA, wheel_name("macosx_11_0_arm64"))
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                status = cw.main([path], WheelSet.MACOS)
        self.assertEqual(1, status)
        self.assertIn("macosx_11_0_x86_64", captured.getvalue())

    def test_the_set_of_a_leg_is_held_to_the_python_that_the_pyproject_names(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cw, "python_tag", return_value="cp399"):
            named = [self.wheel(tmp, GOOD, METADATA, wheel_name(platform, "cp399")) for platform in WheelSet.MACOS]
            other_directory = pathlib.Path(tmp) / "other"
            other_directory.mkdir()
            other = [self.wheel(other_directory, GOOD, METADATA, wheel_name(platform)) for platform in WheelSet.MACOS]
            self.assertEqual(0, cw.main(named, WheelSet.MACOS))
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                self.assertEqual(1, cw.main(other, WheelSet.MACOS))
        self.assertIn("cp399-abi3", captured.getvalue())

    def test_a_wrong_set_of_wheels_stops_before_any_is_opened(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(1, cw.main(["wheelhouse/*.whl"], ("win_amd64",)))

    def test_no_platforms_means_no_expectation_on_the_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [self.wheel(tmp, GOOD, METADATA, wheel_name(platform)) for platform in WheelSet.MACOS]
            self.assertEqual(0, cw.main(paths))

    def test_a_windows_wheel_without_the_cpp_runtime_exits_one_and_names_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.wheel(tmp, GOOD, METADATA, Runtime.WINDOWS)
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                status = cw.main([path])
        self.assertEqual(1, status)
        self.assertIn("msvcp140", captured.getvalue())

    def release(self, directory, metadata=METADATA):
        wheels = [
            self.wheel(directory, GOOD, metadata, wheel_name(platform)) for platform in WheelSet.MACOS
        ]
        return [write_sdist(directory), *wheels]

    def test_a_release_of_an_sdist_and_its_wheels_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(0, cw.main(self.release(tmp), WheelSet.MACOS, "3.2.0"))

    def test_a_release_checks_the_wheels_for_the_platforms_but_not_the_sdist(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = self.release(tmp)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(1, cw.main(paths, ("win_amd64",), "3.2.0"))

    def test_a_release_without_its_sdist_exits_one_and_names_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                status = cw.main(self.release(tmp)[1:], WheelSet.MACOS, "3.2.0")
        self.assertEqual(1, status)
        self.assertIn(ReleaseSet.SDIST, captured.getvalue())

    def test_a_release_of_another_version_exits_one_before_any_file_is_opened(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(1, cw.main(["dist/robotiq_mcp-3.1.0.tar.gz", "dist/*.whl"], (), "3.2.0"))

    def test_a_wheel_whose_metadata_says_another_version_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = self.release(tmp, metadata=METADATA.replace("Version: 3.2.0", "Version: 3.1.0"))
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                status = cw.main(paths, WheelSet.MACOS, "3.2.0")
        self.assertEqual(1, status)
        self.assertIn("3.2.0", captured.getvalue())

    def test_an_sdist_whose_metadata_says_another_version_exits_one_and_names_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = self.release(tmp)
            paths[0] = write_sdist(tmp, pkg_info="Name: robotiq-mcp\nVersion: 3.1.0\n")
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                status = cw.main(paths, WheelSet.MACOS, "3.2.0")
        self.assertEqual(1, status)
        self.assertIn(f"{ReleaseSet.SDIST}: ", captured.getvalue())

    def test_an_sdist_with_nothing_in_it_exits_one_and_names_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = self.release(tmp)
            pathlib.Path(paths[0]).write_bytes(b"")
            captured = io.StringIO()
            with contextlib.redirect_stderr(captured):
                status = cw.main(paths, WheelSet.MACOS, "3.2.0")
        self.assertEqual(1, status)
        self.assertIn(f"{ReleaseSet.SDIST}: ", captured.getvalue())

    def test_without_a_release_the_version_is_not_looked_at(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.wheel(tmp, GOOD, METADATA.replace("Version: 3.2.0", "Version: 3.1.0"))
            self.assertEqual(0, cw.main([path]))

    def test_one_bad_wheel_among_several_fails_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = self.wheel(tmp, GOOD, METADATA)
            bad_directory = pathlib.Path(tmp) / "bad"
            bad_directory.mkdir()
            bad = self.wheel(bad_directory, GOOD[:3], METADATA)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(1, cw.main([good, bad]))


class Command(unittest.TestCase):
    PLATFORMS = "macosx_11_0_arm64 macosx_11_0_x86_64"

    def run_tool(self, *arguments, script=cw.__file__):
        return subprocess.run([sys.executable, "-I", script, *arguments], capture_output=True, text=True)

    def project(self, directory, pyproject):
        tools = pathlib.Path(directory) / "tools"
        tools.mkdir()
        shutil.copy(cw.__file__, tools / "check_wheel.py")
        if pyproject is not None:
            (pathlib.Path(directory) / "pyproject.toml").write_text(pyproject)
        return str(tools / "check_wheel.py")

    def test_it_prints_the_python_tag_of_the_pyproject(self):
        done = self.run_tool("--python-tag")
        self.assertEqual((0, f"{PY}\n"), (done.returncode, done.stdout))

    def test_it_prints_the_python_tag_that_its_pyproject_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = self.project(tmp, '[tool.scikit-build]\nwheel.py-api = "cp399"\n')
            done = self.run_tool("--python-tag", script=script)
        self.assertEqual((0, "cp399\n"), (done.returncode, done.stdout))

    def test_a_pyproject_without_a_python_tag_makes_it_exit_one_and_print_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = self.project(tmp, "[tool.scikit-build]\n")
            done = self.run_tool("--python-tag", script=script)
        self.assertEqual((1, ""), (done.returncode, done.stdout))
        self.assertIn("py-api", done.stderr)

    def test_a_missing_pyproject_makes_it_exit_one_and_print_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = self.project(tmp, None)
            done = self.run_tool("--python-tag", script=script)
        self.assertEqual((1, ""), (done.returncode, done.stdout))

    def test_the_python_tag_of_its_pyproject_decides_the_set_of_a_leg(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = self.project(tmp, '[tool.scikit-build]\nwheel.py-api = "cp399"\n')
            platforms = self.PLATFORMS.split()
            paths = [write_wheel(tmp, GOOD, METADATA, wheel_name(platform, "cp399")) for platform in platforms]
            done = self.run_tool("--platforms", self.PLATFORMS, *paths, script=script)
        self.assertEqual((0, ""), (done.returncode, done.stderr))

    def test_the_platforms_of_a_leg_are_one_argument(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [write_wheel(tmp, GOOD, METADATA, wheel_name(platform)) for platform in self.PLATFORMS.split()]
            done = self.run_tool("--platforms", self.PLATFORMS, *paths)
        self.assertEqual((0, ""), (done.returncode, done.stderr))

    def test_a_leg_with_a_wheel_missing_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_wheel(tmp, GOOD, METADATA, wheel_name("macosx_11_0_arm64"))
            done = self.run_tool("--platforms", self.PLATFORMS, path)
        self.assertEqual(1, done.returncode)
        self.assertIn("macosx_11_0_x86_64", done.stderr)

    def test_a_release_is_one_version_and_its_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [write_sdist(tmp)] + [write_wheel(tmp, GOOD, METADATA, wheel_name(p)) for p in self.PLATFORMS.split()]
            done = self.run_tool("--release", "3.2.0", "--platforms", self.PLATFORMS, *paths)
            other = self.run_tool("--release", "3.3.0", "--platforms", self.PLATFORMS, *paths)
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        self.assertEqual(1, other.returncode)
        self.assertIn("robotiq_mcp-3.3.0.tar.gz", other.stderr)

    def test_a_release_must_be_three_numbers(self):
        for version in ("3.2", "v3.2.0", "3.2.0rc1", ""):
            self.assertEqual(2, self.run_tool("--release", version, "x.whl").returncode, version)

    def test_no_wheel_is_a_usage_error(self):
        self.assertEqual(2, self.run_tool().returncode)

    def test_an_empty_list_of_platforms_is_a_usage_error_and_no_wheel_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [write_wheel(tmp, GOOD, METADATA, wheel_name(platform)) for platform in self.PLATFORMS.split()]
            for empty in ("", "  "):
                with self.subTest(repr(empty)):
                    done = self.run_tool("--platforms", empty, *paths)
                    self.assertEqual(2, done.returncode)
                    self.assertIn("--platforms", done.stderr)

    def test_a_release_without_platforms_is_a_usage_error_and_no_file_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [write_sdist(tmp)] + [write_wheel(tmp, GOOD, METADATA, wheel_name(p)) for p in self.PLATFORMS.split()]
            done = self.run_tool("--release", "3.2.0", *paths)
        self.assertEqual(2, done.returncode)
        self.assertIn("--platforms", done.stderr)

    def test_the_python_tag_is_refused_together_with_a_wheel_platforms_or_a_release(self):
        for arguments in (
            ("--python-tag", "x.whl"),
            ("--python-tag", "--platforms", self.PLATFORMS),
            ("--python-tag", "--release", "3.2.0"),
        ):
            with self.subTest(arguments):
                done = self.run_tool(*arguments)
                self.assertEqual((2, ""), (done.returncode, done.stdout))
                self.assertIn("--python-tag", done.stderr)


if __name__ == "__main__":
    unittest.main()
