#!/usr/bin/env python3
"""Tests for _backend/editable_wheel.py and its module patterns: run with `python3 test_editable_wheel.py`."""

import base64
import hashlib
import pathlib
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "_backend"))
import editable_wheel as ew  # noqa: E402

REPOSITORY = pathlib.Path(__file__).resolve().parents[3]

DIST = "robotiq_mcp-3.2.0.dist-info"
BUILT = {
    "robotiq_mcp/__init__.py": b"VERSION = 1\n",
    "robotiq_mcp/_core.abi3.so": b"compiled module",
    "robotiq_mcp/_core.pyi": b"def f() -> None: ...\n",
    f"{DIST}/METADATA": b"Name: robotiq-mcp\n",
    f"{DIST}/WHEEL": b"Wheel-Version: 1.0\n",
    f"{DIST}/entry_points.txt": b"[console_scripts]\nrobotiq-mcp = robotiq_mcp.server:main\n",
    f"{DIST}/licenses/LICENSE": b"licence",
    f"{DIST}/RECORD": b"stale,,\n",
}


class MakeEditable(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = pathlib.Path(self.directory.name)
        self.package = self.root / "project" / "robotiq_mcp"
        self.package.mkdir(parents=True)

    def build(self, files=BUILT, name="robotiq_mcp-3.2.0-cp312-abi3-macosx_11_0_arm64.whl"):
        path = self.root / name
        with zipfile.ZipFile(path, "w") as wheel:
            for entry, data in files.items():
                wheel.writestr(entry, data)
        return path

    def read(self, path):
        with zipfile.ZipFile(path) as wheel:
            return {name: wheel.read(name) for name in wheel.namelist()}

    def test_the_compiled_module_lands_in_the_source_package(self):
        ew.make_editable(self.build(), self.package)

        self.assertEqual(b"compiled module", (self.package / "_core.abi3.so").read_bytes())

    def test_a_windows_module_lands_there_too(self):
        files = {name.replace("_core.abi3.so", "_core.pyd"): data for name, data in BUILT.items()}

        ew.make_editable(self.build(files), self.package)

        self.assertEqual(b"compiled module", (self.package / "_core.pyd").read_bytes())

    def test_the_wheel_no_longer_carries_the_package(self):
        path = self.build()
        ew.make_editable(path, self.package)

        self.assertEqual([], [name for name in self.read(path) if name.startswith("robotiq_mcp/")])

    def test_a_pth_file_puts_the_project_folder_on_the_path(self):
        path = self.build()
        ew.make_editable(path, self.package)

        self.assertEqual(f"{self.package.parent}\n".encode(), self.read(path)["robotiq_mcp_editable.pth"])

    def test_the_metadata_and_the_command_survive(self):
        path = self.build()
        ew.make_editable(path, self.package)

        kept = self.read(path)
        for name in (f"{DIST}/METADATA", f"{DIST}/WHEEL", f"{DIST}/entry_points.txt", f"{DIST}/licenses/LICENSE"):
            self.assertEqual(BUILT[name], kept[name], name)

    def test_the_record_lists_every_file_with_its_hash_and_size(self):
        path = self.build()
        ew.make_editable(path, self.package)

        files = self.read(path)
        lines = files[f"{DIST}/RECORD"].decode().splitlines()
        self.assertEqual(sorted(files), sorted(line.split(",")[0] for line in lines))
        for line in lines:
            name, digest, size = line.split(",")
            if name.endswith("/RECORD"):
                self.assertEqual(("", ""), (digest, size))
                continue
            expected = base64.urlsafe_b64encode(hashlib.sha256(files[name]).digest()).rstrip(b"=").decode()
            self.assertEqual((f"sha256={expected}", str(len(files[name]))), (digest, size), name)

    def test_a_wheel_without_the_compiled_module_is_refused(self):
        files = {name: data for name, data in BUILT.items() if "_core.abi3.so" not in name}
        path = self.build(files)

        with self.assertRaisesRegex(RuntimeError, "no compiled module"):
            ew.make_editable(path, self.package)
        self.assertIn("robotiq_mcp/__init__.py", self.read(path))


class ModuleNames(unittest.TestCase):
    def test_a_stable_abi_or_a_versioned_module_of_any_platform_is_a_module(self):
        modules = ("_core.abi3.so", "_core.so", "_core.cpython-312-darwin.so", "_core.pyd", "_core.cp312-win_amd64.pyd")
        for name in modules:
            self.assertTrue(ew.is_module(name), name)

    def test_the_stubs_the_python_files_and_the_leftovers_are_not_modules(self):
        others = ("_core.pyi", "__init__.py", "server.py", "other.so", "libcore.so", "other.pyd")
        leftovers = ("_core.so.bak", "_core.so.dSYM", "_core.pyd.bak")
        for name in others + leftovers:
            self.assertFalse(ew.is_module(name), name)

    def test_the_gitignore_names_each_pattern_for_the_package_folder(self):
        ignored = (REPOSITORY / ".gitignore").read_text(encoding="utf-8").splitlines()

        for pattern in ew.MODULE_PATTERNS:
            self.assertIn(f"/grippers/mcp/robotiq_mcp/{pattern}", ignored)


if __name__ == "__main__":
    unittest.main()
