from __future__ import annotations

import json
import re
import struct
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PLUGIN_PATH = Path("claude-plugin/robotiq-connector")
SKILL_PATH = Path("skills/gripper-setup/SKILL.md")
SERVER = "gripper"
LAUNCHER = "uvx"
PIN = re.compile(r"robotiq-mcp==[0-9]+\.[0-9]+\.[0-9]+")
OPTION_KEY = "userConfig"
RESERVED_NAMES = {"claude", "anthropic", "official", "plugin", "mcp", "test"}
AVOIDED_WORDS = re.compile(r"mcp|official|endorse|partner", re.IGNORECASE)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ICON_LIMIT = 2 * 1024 * 1024
ICON_SIZES = range(512, 2049)


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def check_launcher(servers: Any) -> list[Finding]:
    entries = servers.get("mcpServers", {})
    if list(entries) != [SERVER]:
        return [Finding("launcher", f"the only server must be named {SERVER}")]
    server = entries[SERVER]
    args = server.get("args")
    pinned = isinstance(args, list) and len(args) == 1 and isinstance(args[0], str) and bool(PIN.fullmatch(args[0]))
    if set(server) - {"command", "args"} or server.get("command") != LAUNCHER or not pinned:
        return [Finding("launcher", f"the server must run `{LAUNCHER} robotiq-mcp==X.Y.Z` with nothing else")]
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
        Finding("listing-text", f"{field} contains '{match.group(0)}', a word the directory reserves or distrusts")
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
    return findings


def check_hosts(manifest: Any) -> list[Finding]:
    hosts = manifest.get("network", {}).get("hosts")
    if not (isinstance(hosts, list) and hosts and all(isinstance(host, str) and host for host in hosts)):
        return [Finding("hosts", "plugin.json must list the hosts the plugin reaches under network.hosts")]
    return []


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


def check_repository(root: Path) -> list[Finding]:
    plugin = root / PLUGIN_PATH
    try:
        marketplace = load(root / ".claude-plugin" / "marketplace.json")
        manifest = load(plugin / ".claude-plugin" / "plugin.json")
        servers = load(plugin / ".mcp.json")
        skill = (plugin / SKILL_PATH).read_text(encoding="utf-8") if (plugin / SKILL_PATH).is_file() else ""
    except (OSError, ValueError) as error:
        return [Finding("structure", str(error))]
    try:
        return [
            *check_launcher(servers),
            *check_options(manifest),
            *check_listing_text(marketplace, manifest, skill),
            *check_names(marketplace, manifest),
            *check_hosts(manifest),
            *check_icon(plugin, manifest),
        ]
    except (AttributeError, TypeError) as error:
        return [Finding("structure", f"a file holds a value of the wrong type: {error}")]


def claude_commands(root: Path) -> list[list[str]]:
    return [
        ["claude", "plugin", "validate", "--profile", "directory", "--strict", str(root / PLUGIN_PATH)],
        ["claude", "plugin", "validate", "--strict", str(root)],
    ]


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    failed = False
    for finding in check_repository(root):
        print(f"{finding.rule}: {finding.message}")
        failed = True
    for command in claude_commands(root):
        try:
            failed = subprocess.run(command, check=False).returncode != 0 or failed
        except FileNotFoundError:
            print("claude is not installed: it is needed to run the directory validation")
            return 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
