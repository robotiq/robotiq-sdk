#!/usr/bin/env python3
"""Fail if a robotiq-grippers wheel lacks something a published one needs.

A wheel must be tagged cp312-abi3 and hold a stable-ABI module (a
version-specific one is tagged abi3 and then fails to import on other
Pythons), the stubs and py.typed, the licence texts of the SDK and of what is
linked into the module, and the metadata the package index and the plugin
directory show. A Windows wheel must also carry the C++ runtime (msvcp140.dll),
which a customer's PC may not have. The platform tag is not checked.

    python3 tools/check_wheel.py dist/*.whl
"""

import pathlib
import re
import sys
import zipfile

PACKAGE_FILES = ("__init__.py", "_core.pyi", "py.typed")
LICENCES = ("LICENSE", "nanobind-LICENSE", "nanomodbus-LICENSE", "robin-map-LICENSE")
MODULE = re.compile(r"robotiq_grippers/_core(\.abi3\.so|\.pyd)")
TAG = "-cp312-abi3-"
WINDOWS_TAG = "-win_amd64"
CPP_RUNTIME = re.compile(r"robotiq_grippers\.libs/msvcp140.*\.dll", re.IGNORECASE)
METADATA = ("License-Expression: BSD-3-Clause AND MIT", "Project-URL: Homepage", "Project-URL: Issues", "Author-Email:")


def problems(names, metadata):
    found = []
    if not any(MODULE.fullmatch(name) for name in names):
        found.append("no stable-ABI module robotiq_grippers/_core.abi3.so (or _core.pyd)")
    for name in PACKAGE_FILES:
        if f"robotiq_grippers/{name}" not in names:
            found.append(f"robotiq_grippers/{name} is missing")
    for name in LICENCES:
        if not any(entry.endswith((f".dist-info/licenses/{name}", f".dist-info/licenses/licenses/{name}")) for entry in names):
            found.append(f"the licence text {name} is missing from the dist-info")
    for line in METADATA:
        if line not in metadata:
            found.append(f"the metadata has no '{line}'")
    return found


def tag_problems(filename):
    return [] if TAG in filename else [f"the file name does not carry the {TAG.strip('-')} tag"]


def runtime_problems(filename, names):
    if WINDOWS_TAG not in filename or any(CPP_RUNTIME.fullmatch(name) for name in names):
        return []
    return ["no robotiq_grippers.libs/msvcp140*.dll: a PC without the Visual C++ Redistributable could not import it"]


def main(paths):
    failed = False
    for path in paths:
        with zipfile.ZipFile(path) as wheel:
            names = wheel.namelist()
            metadata = next((wheel.read(n).decode() for n in names if n.endswith(".dist-info/METADATA")), "")
        filename = pathlib.Path(path).name
        for problem in tag_problems(filename) + problems(names, metadata) + runtime_problems(filename, names):
            print(f"{filename}: {problem}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) if len(sys.argv) > 1 else sys.exit("usage: check_wheel.py WHEEL..."))
