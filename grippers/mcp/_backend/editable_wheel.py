"""Turns the wheel built from a source tree into an editable install of that tree.

The compiled module goes into the package folder of the source tree, and the wheel keeps only its metadata and a
.pth file that puts the project folder on the path, so the Python files are the ones in the source tree.
"""

import base64
import fnmatch
import hashlib
import pathlib
import zipfile

MODULE_PATTERNS = ("_core*.so", "_core*.pyd")


def is_module(name):
    return any(fnmatch.fnmatch(name, pattern) for pattern in MODULE_PATTERNS)


def _record_line(name, data):
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return f"{name},sha256={digest},{len(data)}"


def make_editable(wheel, package_directory):
    package = package_directory.name
    kept = {}
    modules = {}
    with zipfile.ZipFile(wheel) as archive:
        for name in archive.namelist():
            path = pathlib.PurePosixPath(name)
            if path.parent.name == package and is_module(path.name):
                modules[path.name] = archive.read(name)
            elif ".dist-info/" in name and not name.endswith("/RECORD"):
                kept[name] = archive.read(name)
    if not modules:
        raise RuntimeError(f"no compiled module _core in {wheel.name}")
    for name, data in modules.items():
        (package_directory / name).write_bytes(data)
    kept[f"{package}_editable.pth"] = f"{package_directory.parent}\n".encode()
    record = next(name for name in kept if name.endswith(".dist-info/METADATA")).replace("METADATA", "RECORD")
    lines = [_record_line(name, data) for name, data in kept.items()]
    kept[record] = ("\n".join([*lines, f"{record},,"]) + "\n").encode()
    with zipfile.ZipFile(wheel, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in kept.items():
            archive.writestr(name, data)
