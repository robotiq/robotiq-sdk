# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import argparse
import ast
import json
import re
import struct
import subprocess
import sys
import tomllib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PLUGIN_PATH = Path("claude-plugin/robotiq-connector")
PRIVACY_PATH = PLUGIN_PATH.parent / "PRIVACY.md"
SKILL_PATH = Path("skills/gripper-setup/SKILL.md")
VERSION_PATH = Path("VERSION")
BACKEND_PATH = Path("grippers/mcp/robotiq_mcp/backend.py")
SERVER = "gripper"
LAUNCHER = "uv"
PLUGIN_ROOT = "${CLAUDE_PLUGIN_ROOT}"
MCP_FILE = ".mcp.json"
PROJECT_FILE = "pyproject.toml"
LOCK_FILE = "uv.lock"
SCRIPT_FILE = "server.py"
LAUNCHER_ARGS = [
    "run",
    "--directory",
    PLUGIN_ROOT,
    "--project",
    PLUGIN_ROOT,
    "--frozen",
    "--isolated",
    "--no-dev",
    "--no-build",
    "--no-config",
    "--no-python-downloads",
    f"{PLUGIN_ROOT}/{SCRIPT_FILE}",
]
PIN = re.compile(r"robotiq-mcp==[0-9]+\.[0-9]+\.[0-9]+")
PROJECT_KEYS = {"name", "version", "requires-python", "dependencies"}
REQUIRES_PYTHON = ">=3.12"
UV_FLOOR = "0.7.22"
UV_FLOOR_PATH = Path(".github/uv-floor/requirements.txt")
PINNED_REQUIREMENT = re.compile(r"^([\w.-]+)==(\S+)", re.MULTILINE)
README_FOLDER = "<plugin folder>"
REGISTRY = "https://pypi.org/simple"
WHEEL_HOSTNAME = "files.pythonhosted.org"
WHEEL_HOST = f"https://{WHEEL_HOSTNAME}/"
SCRIPT_BLOCK = re.compile(r"^# /// script\s*$", re.MULTILINE)
PIN_IN_TEXT = re.compile(r"(?<![\w-])robotiq-mcp==[0-9][\w.+-]*")
UV_VERSION_IN_TEXT = re.compile(r"(?<![\w.])0\.\d+\.\d+(?!\.?\w)")
OPTION_KEY = "userConfig"
PLUGIN_FILES = {
    ".claude-plugin/plugin.json",
    MCP_FILE,
    PROJECT_FILE,
    LOCK_FILE,
    SCRIPT_FILE,
    "README.md",
    "LICENSE",
    "assets/robotiq-logo.png",
    SKILL_PATH.as_posix(),
}
MANIFEST_KEYS = {
    "name",
    "displayName",
    "version",
    "description",
    "author",
    "license",
    "keywords",
    "icon",
    "homepage",
    "repository",
    "supportUrl",
    "documentationUrl",
    "privacyPolicyUrl",
    "network",
}
MARKETPLACE_ENTRY_KEYS = {"name", "source", "description"}
RESERVED_NAMES = {"claude", "anthropic", "official", "plugin", "mcp", "test"}
AVOIDED_WORDS = re.compile(r"mcp|official|endorse|partner", re.IGNORECASE)
CREDENTIAL = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}")
REFUSED_ATTRIBUTES = "export-ignore|export-subst|filter|ident|working-tree-encoding"
REFUSED_ATTRIBUTE = re.compile(rf"(?:^|\s)[-!]?(?:{REFUSED_ATTRIBUTES})(?:=|\s|$)")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
TEXT_FILE_LIMIT = 256 * 1024
ICON_LIMIT = 2 * 1024 * 1024
ICON_SIZES = range(512, 2049)


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def check_launcher(servers: Any) -> list[Finding]:
    entries = servers.get("mcpServers", {})
    if list(entries) != [SERVER]:
        return [Finding("launcher", f"the only server must be named {SERVER}")]
    server = entries[SERVER]
    if set(server.keys()) != {"command", "args"} or server["command"] != LAUNCHER or server["args"] != LAUNCHER_ARGS:
        return [Finding("launcher", f"the server must run `{LAUNCHER} {' '.join(LAUNCHER_ARGS)}` with nothing else")]
    return []


def locked_pin(project: Any) -> str | None:
    dependencies = project.get("project", {}).get("dependencies")
    if (
        isinstance(dependencies, list)
        and len(dependencies) == 1
        and isinstance(dependencies[0], str)
        and PIN.fullmatch(dependencies[0])
    ):
        return dependencies[0]
    return None


def check_project(project: Any, pin: str | None) -> list[Finding]:
    findings = []
    if set(project) != {"project"}:
        findings.append(
            Finding(
                "project",
                f"{PROJECT_FILE} must hold only the [project] table",
            )
        )
    table = project.get("project", {})
    if set(table) != PROJECT_KEYS:
        findings.append(
            Finding(
                "project",
                f"[project] must hold only {', '.join(sorted(PROJECT_KEYS))}",
            )
        )
    if table.get("requires-python") != REQUIRES_PYTHON:
        findings.append(
            Finding("project", f"requires-python must be {REQUIRES_PYTHON}, the Python the program's wheels need")
        )
    if pin is None:
        findings.append(Finding("project", f"{PROJECT_FILE} must depend on robotiq-mcp==X.Y.Z and on nothing else"))
    return findings


def check_lock(lock: Any, pin: str | None) -> list[Finding]:
    packages = lock.get("package", [])
    own = [package for package in packages if package.get("source") == {"virtual": "."}]
    findings = []
    if lock.get("requires-python") != REQUIRES_PYTHON:
        findings.append(Finding("lock", f"{LOCK_FILE} must be locked for requires-python {REQUIRES_PYTHON}"))
    if len(own) != 1:
        findings.append(Finding("lock", f"{LOCK_FILE} must hold the project itself once"))
    for package in (package for package in packages if package not in own):
        name = package.get("name")
        wheels = package.get("wheels")
        if package.get("source") != {"registry": REGISTRY}:
            findings.append(Finding("lock", f"{name} in {LOCK_FILE} does not come from PyPI"))
        elif not wheels or not all(
            str(wheel.get("url", "")).startswith(WHEEL_HOST) and str(wheel.get("hash", "")).startswith("sha256:")
            for wheel in wheels
        ):
            findings.append(Finding("lock", f"{name} in {LOCK_FILE} must have only wheels from PyPI, each with a hash"))
    if pin is not None:
        version = pin.removeprefix("robotiq-mcp==")
        if {package.get("version") for package in packages if package.get("name") == "robotiq-mcp"} != {version}:
            findings.append(
                Finding("lock", f"{LOCK_FILE} must lock robotiq-mcp at {version}, the pin of {PROJECT_FILE}")
            )
        required = [{"name": "robotiq-mcp", "specifier": f"=={version}"}]
        if any(package.get("metadata", {}).get("requires-dist") != required for package in own):
            findings.append(Finding("lock", f"{LOCK_FILE} was locked for another requirement than {pin}: run uv lock"))
    return findings


def check_script(text: str | None) -> list[Finding]:
    if text is not None and SCRIPT_BLOCK.search(text):
        return [Finding("script", f"{SCRIPT_FILE} must not hold a `# /// script` block")]
    return []


def check_pin_stated(pin: str | None, text: str | None, rule: str, name: str, required: bool = True) -> list[Finding]:
    if text is None or pin is None:
        return []
    found = {found.rstrip(".") for found in PIN_IN_TEXT.findall(text)}
    if found != {pin} and (required or found):
        return [Finding(rule, f"{name} must name {pin}, the pin of {PROJECT_FILE}, and no other version")]
    return []


def launcher_command() -> str:
    words = [LAUNCHER, *LAUNCHER_ARGS]
    return " ".join(f'"{word.replace(PLUGIN_ROOT, README_FOLDER)}"' if PLUGIN_ROOT in word else word for word in words)


def check_command_stated(text: str | None) -> list[Finding]:
    if text is not None and launcher_command() not in text:
        return [Finding("readme", f"the README must give the command of the launcher: {launcher_command()}")]
    return []


def check_uv_floor(text: str | None, name: str) -> list[Finding]:
    if text is not None and set(UV_VERSION_IN_TEXT.findall(text)) != {UV_FLOOR}:
        return [
            Finding("uv-version", f"{name} must name uv {UV_FLOOR}, the oldest uv that runs the plugin, and no other")
        ]
    return []


def safety_notice(root: Path) -> str | None:
    source = read_text(root / BACKEND_PATH)
    if source is None:
        return None
    try:
        for node in ast.parse(source).body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "SAFETY_NOTICE" for target in node.targets
            ):
                notice = ast.literal_eval(node.value)
                return notice if isinstance(notice, str) else None
    except (SyntaxError, ValueError):
        return None
    return None


def check_uv_floor_file(text: str | None) -> list[Finding]:
    if text is None or PINNED_REQUIREMENT.findall(text) != [("uv", UV_FLOOR)]:
        return [
            Finding(
                "uv-floor-file",
                f"{UV_FLOOR_PATH.as_posix()} must pin uv=={UV_FLOOR}, the floor of the launcher job, and nothing else",
            )
        ]
    return []


def check_notice_quoted(pin: str | None, readme: str | None, root: Path) -> list[Finding]:
    version = read_text(root / VERSION_PATH)
    if readme is None or version is None or pin is None:
        return []
    if pin != f"robotiq-mcp=={version.strip()}":
        return []
    notice = safety_notice(root)
    if notice is None:
        return [Finding("notice", f"the safety notice of {pin} could not be read from {BACKEND_PATH}")]
    if " ".join(notice.split()) not in " ".join(readme.split()):
        return [Finding("notice", f"the README must quote the safety notice of {pin} as {BACKEND_PATH} holds it")]
    return []


def check_options(manifest: Any) -> list[Finding]:
    if OPTION_KEY in manifest:
        return [
            Finding(
                "options",
                "the plugin must declare no options: Claude Desktop drops a server that refers "
                "to plugin options, even when every option has a default",
            )
        ]
    return []


def listing_fields(marketplace: Any, manifest: Any, skill: str) -> Iterator[tuple[str, str]]:
    yield "plugin name", str(manifest.get("name", ""))
    yield "plugin display name", str(manifest.get("displayName", ""))
    yield "plugin description", str(manifest.get("description", ""))
    yield "plugin author", str(manifest.get("author", {}).get("name", ""))
    for keyword in manifest.get("keywords", []):
        yield "plugin keyword", str(keyword)
    yield "marketplace name", str(marketplace.get("name", ""))
    yield "marketplace description", str(marketplace.get("description", ""))
    yield "marketplace owner", str(marketplace.get("owner", {}).get("name", ""))
    for entry in marketplace.get("plugins", []):
        yield "marketplace entry name", str(entry.get("name", ""))
        yield "marketplace entry description", str(entry.get("description", ""))
    for description in re.findall(r"^description:\s*(.+)$", skill, re.MULTILINE):
        yield "skill description", description


def check_listing_text(marketplace: Any, manifest: Any, skill: str) -> list[Finding]:
    findings = [
        Finding("listing-text", f"{field} contains '{match.group(0)}', a word a listing must avoid")
        for field, text in listing_fields(marketplace, manifest, skill)
        if (match := AVOIDED_WORDS.search(text))
    ]
    if manifest.get("name") in RESERVED_NAMES:
        findings.append(Finding("listing-text", f"'{manifest['name']}' is a reserved plugin name"))
    for field, text in (
        ("name", manifest.get("name", "")),
        ("displayName", manifest.get("displayName", "")),
        ("author.name", manifest.get("author", {}).get("name", "")),
    ):
        if not str(text).isascii():
            findings.append(Finding("listing-text", f"{field} must be ASCII: look-alike letters block the submission"))
    return findings


def check_manifest_keys(manifest: Any) -> list[Finding]:
    return [
        Finding("manifest", f"plugin.json key '{key}' is not allowed: components belong in files the checks cover")
        for key in sorted(set(manifest) - MANIFEST_KEYS - {OPTION_KEY})
    ]


def check_names(marketplace: Any, manifest: Any) -> list[Finding]:
    entries = marketplace.get("plugins", [])
    if len(entries) != 1:
        return [Finding("names", "the marketplace must list exactly one plugin")]
    findings = []
    if entries[0].get("name") != manifest.get("name"):
        findings.append(Finding("names", "the marketplace entry name differs from the plugin name"))
    if entries[0].get("description") != manifest.get("description"):
        findings.append(Finding("names", "the marketplace entry description differs from the plugin description"))
    if entries[0].get("source") != f"./{PLUGIN_PATH.as_posix()}":
        findings.append(Finding("names", f"the marketplace entry source must be ./{PLUGIN_PATH.as_posix()}"))
    for key in sorted(set(entries[0]) - MARKETPLACE_ENTRY_KEYS):
        findings.append(Finding("names", f"the marketplace entry key '{key}' is not allowed"))
    return findings


def declared_hosts(manifest: Any) -> list[str] | None:
    hosts = manifest.get("network", {}).get("hosts")
    if isinstance(hosts, list) and hosts and all(isinstance(host, str) and host for host in hosts):
        return hosts
    return None


def check_hosts(manifest: Any) -> list[Finding]:
    hosts = declared_hosts(manifest)
    if hosts is None:
        return [Finding("hosts", "plugin.json must list the hosts the plugin reaches under network.hosts")]
    if WHEEL_HOSTNAME not in hosts:
        return [Finding("hosts", f"plugin.json must list {WHEEL_HOSTNAME}, where {LOCK_FILE} takes every wheel from")]
    return []


def check_stated_hosts(manifest: Any, texts: dict[str, str | None]) -> list[Finding]:
    hosts = declared_hosts(manifest)
    if hosts is None:
        return []
    return [
        Finding("hosts", f"{host} is in plugin.json but not in {name}")
        for name, text in texts.items()
        if text is not None
        for host in hosts
        if host not in text
    ]


def check_icon(plugin: Path, manifest: Any) -> list[Finding]:
    declared = manifest.get("icon")
    if not isinstance(declared, str):
        return [Finding("icon", "plugin.json declares no icon")]
    try:
        data = (plugin / declared).read_bytes()
    except OSError:
        return [Finding("icon", f"{declared} does not exist")]
    if not data.startswith(PNG_SIGNATURE) or len(data) < 24:
        return [Finding("icon", f"{declared} is not a PNG")]
    width, height = struct.unpack(">II", data[16:24])
    if width != height or width not in ICON_SIZES:
        return [Finding("icon", f"{declared} is {width}x{height}: it must be square, 512 to 2048 pixels")]
    if len(data) >= ICON_LIMIT:
        return [Finding("icon", f"{declared} must be under 2 MiB")]
    return []


def check_file(path: Path, relative: str) -> list[Finding]:
    if path.is_symlink():
        return [Finding("files", f"{relative} is a symbolic link")]
    if path.suffix == ".png":
        return []
    try:
        data = path.read_bytes()
    except OSError:
        return [Finding("files", f"{relative} is tracked but missing from the working tree")]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return [Finding("files", f"{relative} is a binary file")]
    findings = []
    if len(data) >= TEXT_FILE_LIMIT:
        findings.append(Finding("files", f"{relative} is 256 KiB or more"))
    if CREDENTIAL.search(text):
        findings.append(Finding("secrets", f"{relative} holds what looks like a credential"))
    return findings


def tracked_files(root: Path) -> list[str]:
    command = ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    listing = subprocess.run(command, capture_output=True, text=True, check=True)
    return [name for name in listing.stdout.split("\0") if name]


def check_attributes(root: Path, tracked: list[str]) -> list[Finding]:
    findings = []
    for name in tracked:
        if Path(name).name != ".gitattributes":
            continue
        try:
            text = (root / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            findings.append(Finding("files", f"{name} cannot be read as text"))
            continue
        if any(REFUSED_ATTRIBUTE.search(line) for line in text.splitlines() if not line.lstrip().startswith("#")):
            findings.append(
                Finding(
                    "files",
                    f"{name} must not set export-ignore, export-subst, filter, ident or working-tree-encoding",
                )
            )
    return findings


def check_files(root: Path, tracked: list[str]) -> list[Finding]:
    prefix = f"{PLUGIN_PATH.as_posix()}/"
    inside = {name[len(prefix) :] for name in tracked if name.startswith(prefix)}
    findings = [
        Finding("files", f"{name} is not allowed in the plugin folder") for name in sorted(inside - PLUGIN_FILES)
    ]
    findings += [Finding("files", f"{name} is missing or not tracked by git") for name in sorted(PLUGIN_FILES - inside)]
    findings += check_attributes(root, tracked)
    for name in sorted(inside & PLUGIN_FILES):
        findings.extend(check_file(root / PLUGIN_PATH / name, name))
    return findings


def check_repository(root: Path, tracked: list[str] | None = None) -> list[Finding]:
    plugin = root / PLUGIN_PATH
    try:
        marketplace = load(root / ".claude-plugin" / "marketplace.json")
        manifest = load(plugin / ".claude-plugin" / "plugin.json")
        servers = load(plugin / MCP_FILE)
        project = tomllib.loads((plugin / PROJECT_FILE).read_text(encoding="utf-8"))
        lock = tomllib.loads((plugin / LOCK_FILE).read_text(encoding="utf-8"))
        pin = locked_pin(project)
        files = tracked_files(root) if tracked is None else tracked
        skill = (plugin / SKILL_PATH).read_text(encoding="utf-8") if (plugin / SKILL_PATH).is_file() else ""
    except subprocess.CalledProcessError as error:
        return [Finding("structure", (error.stderr or "").strip() or str(error))]
    except (OSError, ValueError) as error:
        return [Finding("structure", str(error))]
    readme = read_text(plugin / "README.md")
    try:
        return [
            *check_launcher(servers),
            *check_project(project, pin),
            *check_lock(lock, pin),
            *check_script(read_text(plugin / SCRIPT_FILE)),
            *check_pin_stated(pin, readme, "readme", "the README"),
            *check_pin_stated(pin, skill, "skill", "the setup skill", required=False),
            *check_command_stated(readme),
            *check_uv_floor(readme, "the README"),
            *check_uv_floor(skill or None, "the setup skill"),
            *check_uv_floor_file(read_text(root / UV_FLOOR_PATH)),
            *check_notice_quoted(pin, readme, root),
            *check_options(manifest),
            *check_manifest_keys(manifest),
            *check_listing_text(marketplace, manifest, skill),
            *check_names(marketplace, manifest),
            *check_hosts(manifest),
            *check_stated_hosts(manifest, {"README.md": readme, "PRIVACY.md": read_text(root / PRIVACY_PATH)}),
            *check_icon(plugin, manifest),
            *check_files(root, files),
        ]
    except (AttributeError, TypeError) as error:
        return [Finding("structure", f"a file holds a value of the wrong type: {error}")]


def claude_commands(root: Path) -> list[list[str]]:
    return [
        ["claude", "plugin", "validate", "--profile", "directory", "--strict", str(root / PLUGIN_PATH)],
        ["claude", "plugin", "validate", "--strict", str(root)],
    ]


def main(argv: Sequence[str] = ()) -> int:
    parser = argparse.ArgumentParser(description="Check the plugin's files, manifest and listing text.")
    parser.add_argument(
        "--skip-validate",
        action="store_true",
        help="do not run `claude plugin validate`, which needs the claude command",
    )
    options = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    failed = False
    for finding in check_repository(root):
        print(f"{finding.rule}: {finding.message}")
        failed = True
    for command in [] if options.skip_validate else claude_commands(root):
        try:
            failed = subprocess.run(command, check=False).returncode != 0 or failed
        except FileNotFoundError:
            print("claude is not installed: it is needed to run claude plugin validate")
            return 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
