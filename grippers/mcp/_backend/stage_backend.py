"""Build backend that builds from a staged copy of the project.

The project depends on files outside this folder: the SDK sources, the CMake modules, the common libraries,
the VERSION file and the licences. The staged copy puts them next to the project, so that an sdist carries
them and a wheel built from the sdist builds exactly like one built from the repository.
"""

import fnmatch
import importlib.metadata
import importlib.util
import os
import pathlib
import shutil
import subprocess
import tempfile

import editable_wheel
from scikit_build_core import build as _skb

PROJECT = pathlib.Path(__file__).resolve().parent.parent
GRIPPERS = PROJECT.parent
REPOSITORY = GRIPPERS.parent
IGNORED_NAMES = (
    "__pycache__",
    "*.pyc",
    "build",
    "build-*",
    "cmake-build-*",
    "_skbuild",
    "dist",
    "*.egg-info",
    "*.whl",
    ".git",
    ".venv",
    "venv",
    ".env",
    ".pytest_cache",
    ".mypy_cache",
    *editable_wheel.MODULE_PATTERNS,
)

get_requires_for_build_wheel = _skb.get_requires_for_build_wheel
get_requires_for_build_sdist = _skb.get_requires_for_build_sdist
get_requires_for_build_editable = _skb.get_requires_for_build_wheel


def _nanobind_licence():
    for file in importlib.metadata.distribution("nanobind").files or []:
        if "licenses" in file.parts:
            return pathlib.Path(file.locate())
    raise RuntimeError("the licence file of the installed nanobind was not found under its dist-info")


def _robin_map_licence():
    nanobind = pathlib.Path(importlib.util.find_spec("nanobind").origin).parent
    header = nanobind / "ext" / "robin_map" / "include" / "tsl" / "robin_hash.h"
    text = header.read_text(encoding="utf-8")
    if not text.startswith("/**"):
        raise RuntimeError(f"the licence comment of robin-map was not found at the top of {header}")
    lines = text[: text.index("*/")].splitlines()[1:]
    return "\n".join(line.removeprefix(" * ").removeprefix(" *") for line in lines).strip() + "\n"


def _is_ignored(name):
    return any(fnmatch.fnmatch(part, pattern) for part in name.parts for pattern in IGNORED_NAMES)


def _git(*arguments, cwd):
    return subprocess.run(["git", *arguments], cwd=cwd, capture_output=True, check=True).stdout.decode("utf-8")


def _listed_by_git(directory):
    try:
        if pathlib.Path(_git("rev-parse", "--show-toplevel", cwd=REPOSITORY).strip()).resolve() != REPOSITORY:
            return None
        listed = _git("ls-files", "-z", "--cached", cwd=directory)
    except (OSError, subprocess.CalledProcessError):
        return None
    return [pathlib.Path(name) for name in listed.split("\0") if name]


def _copy_tree(source, target):
    files = _listed_by_git(source)
    if files is None:
        shutil.copytree(source, target, ignore=shutil.ignore_patterns(*IGNORED_NAMES))
        return
    for name in files:
        if (source / name).is_file() and not _is_ignored(name):
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / name, target / name)


def _stage(target):
    _copy_tree(PROJECT, target)
    _copy_tree(GRIPPERS / "sdk_cpp", target / "grippers" / "sdk_cpp")
    _copy_tree(REPOSITORY / "cmake", target / "cmake")
    _copy_tree(REPOSITORY / "common", target / "common")
    shutil.copy(REPOSITORY / "VERSION", target / "VERSION")
    licenses = target / "licenses"
    licenses.mkdir()
    shutil.copy(GRIPPERS / "LICENSE", licenses / "grippers-sdk-LICENSE")
    shutil.copy(GRIPPERS / "sdk_cpp" / "third_party" / "nanomodbus" / "LICENSE", licenses / "nanomodbus-LICENSE")
    shutil.copy(_nanobind_licence(), licenses / "nanobind-LICENSE")
    (licenses / "robin-map-LICENSE").write_text(_robin_map_licence(), encoding="utf-8")
    pyproject = target / "pyproject.toml"
    original = 'input = "../../VERSION"'
    text = pyproject.read_text(encoding="utf-8")
    if original not in text:
        raise RuntimeError(f"{pyproject} has no line '{original}': update the rewrite in stage_backend.py")
    pyproject.write_text(text.replace(original, 'input = "VERSION"'), encoding="utf-8")


def _build(build, directory, *arguments):
    directory = os.path.abspath(directory)
    if (PROJECT / "VERSION").is_file():
        return build(directory, *arguments)
    previous = os.getcwd()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        staged = pathlib.Path(temporary) / "project"
        _stage(staged)
        os.chdir(staged)
        try:
            return build(directory, *arguments)
        finally:
            os.chdir(previous)


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    return _build(_skb.build_wheel, wheel_directory, config_settings, None)


def build_sdist(sdist_directory, config_settings=None):
    return _build(_skb.build_sdist, sdist_directory, config_settings)


def build_editable(wheel_directory, config_settings=None, metadata_directory=None):
    name = build_wheel(wheel_directory, config_settings, None)
    editable_wheel.make_editable(pathlib.Path(os.path.abspath(wheel_directory)) / name, PROJECT / "robotiq_mcp")
    return name
