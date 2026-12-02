from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PLUGIN_PATH = Path("claude-plugin/robotiq-connector")
SERVER = "gripper"
LAUNCHER = "uvx"
PIN = re.compile(r"robotiq-mcp==[0-9]+\.[0-9]+\.[0-9]+")
OPTION_KEY = "userConfig"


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


def check_repository(root: Path) -> list[Finding]:
    plugin = root / PLUGIN_PATH
    try:
        marketplace = load(root / ".claude-plugin" / "marketplace.json")
        manifest = load(plugin / ".claude-plugin" / "plugin.json")
        servers = load(plugin / ".mcp.json")
    except (OSError, ValueError) as error:
        return [Finding("structure", str(error))]
    try:
        return [
            *check_launcher(servers),
            *check_options(manifest),
            *check_names(marketplace, manifest),
            *check_hosts(manifest),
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
