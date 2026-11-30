#!/usr/bin/env python3
"""Fail if a robotiq-grippers wheel is not fit to publish.

A wheel must hold a stable-ABI module (a version-specific one is tagged abi3
and then fails to import on other Pythons), the stubs and py.typed, the
licence texts of the SDK and of what is linked into the module, and the
metadata the package index and the plugin directory show.

    python3 tools/check_wheel.py dist/*.whl
"""

import pathlib
import re
import sys
import zipfile

PACKAGE_FILES = ("__init__.py", "_core.pyi", "py.typed")
LICENCES = ("LICENSE", "nanobind-LICENSE", "nanomodbus-LICENSE", "robin-map-LICENSE")
MODULE = re.compile(r"robotiq_grippers/_core(\.abi3)?\.(so|pyd)")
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


def main(paths):
    failed = False
    for path in paths:
        with zipfile.ZipFile(path) as wheel:
            names = wheel.namelist()
            metadata = next((wheel.read(n).decode() for n in names if n.endswith(".dist-info/METADATA")), "")
        for problem in problems(names, metadata):
            print(f"{pathlib.Path(path).name}: {problem}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) if len(sys.argv) > 1 else sys.exit("usage: check_wheel.py WHEEL..."))
