#!/usr/bin/env python3
"""Fail if a robotiq-mcp wheel lacks something a published one needs.

A wheel must be tagged abi3 for the Python that wheel.py-api names in
pyproject.toml and hold a stable-ABI module (a version-specific one is tagged
abi3 and then fails to import on other Pythons), the server and the stubs of
the module, the licence texts of the SDK and of what is linked into the module,
and the metadata the package index and the plugin directory show. A Windows
wheel must also carry the C++ runtime (msvcp140.dll), which a customer's PC may
not have. The platform tag is not checked, unless --platforms names the tags
(shell patterns, one string) that the wheels of a build must carry, one wheel
for each. --release X.Y.Z checks the files to publish: the sdist and the wheels
of that version, nothing else, and the version in the metadata of the sdist and of each wheel.

    python3 tools/check_wheel.py dist/*.whl
    python3 tools/check_wheel.py --platforms "macosx_11_0_arm64 macosx_11_0_x86_64" wheelhouse/*.whl
    python3 tools/check_wheel.py --release 3.2.0 --platforms "manylinux_*_x86_64 win_amd64" dist/*
    python3 tools/check_wheel.py --python-tag

--python-tag takes no wheel, no --platforms and no --release; an empty --platforms is an error, and so is a
--release without --platforms.
"""

import argparse
import fnmatch
import pathlib
import re
import sys
import tarfile
import tomllib
import zipfile

PYPROJECT = pathlib.Path(__file__).resolve().parent.parent / "pyproject.toml"
PYTHON_TAG = re.compile(r"cp3\d+")
RELEASE = re.compile(r"\d+\.\d+\.\d+")
PACKAGE = "robotiq_mcp"
PACKAGE_FILES = ("__init__.py", "server.py", "_core.pyi")
SDK_LICENCE = "grippers-sdk-LICENSE"
SDK_NOTICE = "PickNik, Inc."
LICENCES = ("LICENSE", SDK_LICENCE, "nanobind-LICENSE", "nanomodbus-LICENSE", "robin-map-LICENSE")
MODULE = re.compile(rf"{PACKAGE}/_core(\.abi3\.so|\.pyd)")
WINDOWS_TAG = "-win_amd64"
CPP_RUNTIME = re.compile(rf"{PACKAGE}\.libs/msvcp140.*\.dll", re.IGNORECASE)
METADATA = ("License-Expression: BSD-3-Clause AND MIT", "Project-URL: Homepage", "Project-URL: Issues", "Author-Email:")


def licence_entry(names, name):
    suffixes = (f".dist-info/licenses/{name}", f".dist-info/licenses/licenses/{name}")
    return next((entry for entry in names if entry.endswith(suffixes)), None)


def python_tag(pyproject=PYPROJECT):
    with open(pyproject, "rb") as file:
        config = tomllib.load(file)
    setting = config.get("tool", {}).get("scikit-build", {}).get("wheel", {}).get("py-api", "")
    if not PYTHON_TAG.fullmatch(setting):
        sys.exit(f"{pyproject}: tool.scikit-build.wheel.py-api is {setting!r}, not a Python tag such as cp312")
    return setting


def problems(names, metadata):
    found = []
    if not any(MODULE.fullmatch(name) for name in names):
        found.append(f"no stable-ABI module {PACKAGE}/_core.abi3.so (or _core.pyd)")
    for name in PACKAGE_FILES:
        if f"{PACKAGE}/{name}" not in names:
            found.append(f"{PACKAGE}/{name} is missing")
    for name in LICENCES:
        if licence_entry(names, name) is None:
            found.append(f"the licence text {name} is missing from the dist-info")
    for line in METADATA:
        if line not in metadata:
            found.append(f"the metadata has no '{line}'")
    return found


def notice_problems(sdk_licence):
    if sdk_licence is None or SDK_NOTICE in sdk_licence:
        return []
    return [f"the licence text {SDK_LICENCE} does not carry the notice of {SDK_NOTICE}"]


def tag_problems(filename, python):
    tag = f"{python}-abi3"
    return [] if f"-{tag}-" in filename else [f"the file name does not carry the {tag} tag"]


def runtime_problems(filename, names):
    if WINDOWS_TAG not in filename or any(CPP_RUNTIME.fullmatch(name) for name in names):
        return []
    return [f"no {PACKAGE}.libs/msvcp140*.dll: a PC without the Visual C++ Redistributable could not import it"]


def release_problems(filenames, version):
    sdist = f"{PACKAGE}-{version}.tar.gz"
    wheel_start = f"{PACKAGE}-{version}-"
    found = []
    if filenames.count(sdist) != 1:
        found.append(f"expected 1 {sdist}, found {filenames.count(sdist)}")
    wheels = [name for name in filenames if name.startswith(wheel_start) and name.endswith(".whl")]
    if not wheels:
        found.append(f"no wheel of {version}")
    for name in filenames:
        if name != sdist and name not in wheels:
            found.append(f"{name} is neither the sdist nor a wheel of {version}")
    return found


def version_problems(metadata, version):
    return [] if f"Version: {version}" in metadata.splitlines() else [f"the metadata has no 'Version: {version}'"]


def sdist_metadata(path, version):
    try:
        with tarfile.open(path) as sdist:
            file = sdist.extractfile(f"{PACKAGE}-{version}/PKG-INFO")
            return "" if file is None else file.read().decode()
    except (tarfile.TarError, KeyError):
        return ""


def wheel_set_problems(filenames, platforms, python):
    found = []
    for platform in platforms:
        matching = [name for name in filenames if fnmatch.fnmatch(name, f"*-{python}-abi3-{platform}*.whl")]
        if not matching:
            found.append(f"no {python}-abi3 wheel for {platform}")
        elif len(matching) > 1:
            found.append(f"{len(matching)} wheels for {platform}: {', '.join(matching)}")
    if len(filenames) != len(platforms):
        found.append(f"expected {len(platforms)} wheels, found {len(filenames)}")
    return found


def file_names(paths):
    return [pathlib.Path(path).name for path in paths]


def main(paths, platforms=(), release=None):
    python = python_tag()
    wheels = [path for path in paths if path.endswith(".whl")] if release else list(paths)
    sdists = [path for path in paths if path.endswith(".tar.gz")] if release else []
    set_problems = []
    if release:
        set_problems += [f"the release: {problem}" for problem in release_problems(file_names(paths), release)]
    if platforms:
        set_problems += [f"the wheels: {problem}" for problem in wheel_set_problems(file_names(wheels), platforms, python)]
    for problem in set_problems:
        print(problem, file=sys.stderr)
    if set_problems:
        return 1
    failed = False
    for path in sdists:
        for problem in version_problems(sdist_metadata(path, release), release):
            print(f"{pathlib.Path(path).name}: {problem}", file=sys.stderr)
            failed = True
    for path in wheels:
        with zipfile.ZipFile(path) as wheel:
            names = wheel.namelist()
            metadata = next((wheel.read(n).decode() for n in names if n.endswith(".dist-info/METADATA")), "")
            sdk_licence_entry = licence_entry(names, SDK_LICENCE)
            sdk_licence = None if sdk_licence_entry is None else wheel.read(sdk_licence_entry).decode()
        filename = pathlib.Path(path).name
        found = tag_problems(filename, python) + problems(names, metadata) + notice_problems(sdk_licence)
        if release:
            found += version_problems(metadata, release)
        for problem in found + runtime_problems(filename, names):
            print(f"{filename}: {problem}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


def release_version(text):
    if not RELEASE.fullmatch(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not three numbers such as 3.2.0")
    return text


def command_line(arguments):
    parser = argparse.ArgumentParser(description="Fail if a robotiq-mcp wheel lacks something a published one needs.")
    parser.add_argument("wheels", nargs="*", metavar="WHEEL")
    parser.add_argument("--platforms", default=None, metavar="TAGS", help="platform tags, separated by spaces")
    parser.add_argument("--release", type=release_version, metavar="X.Y.Z", help="the version of the files to publish")
    parser.add_argument("--python-tag", action="store_true", help="print the Python tag of pyproject.toml and stop")
    options = parser.parse_args(arguments)
    if options.python_tag and (options.wheels or options.platforms is not None or options.release):
        parser.error("--python-tag only prints the tag: it takes no wheel, no --platforms and no --release")
    if options.platforms is not None and not options.platforms.split():
        parser.error("--platforms names no platform tag")
    if options.release and options.platforms is None:
        parser.error("--release needs --platforms, to hold the files to the platforms of the release")
    if not options.wheels and not options.python_tag:
        parser.error("no wheel given")
    return options


if __name__ == "__main__":
    options = command_line(sys.argv[1:])
    if options.python_tag:
        print(python_tag())
    else:
        sys.exit(main(options.wheels, (options.platforms or "").split(), options.release))
