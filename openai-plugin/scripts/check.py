# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import argparse
import importlib.util
import re
import struct
import subprocess
import sys
import tomllib
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any


def load_program_checks() -> ModuleType:
    path = Path(__file__).resolve().parents[2] / "claude-plugin" / "scripts" / "check.py"
    spec = importlib.util.spec_from_file_location("program_checks", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


program: Any = load_program_checks()

PLUGIN_PATH = Path("openai-plugin/robotiq-connector")
OTHER_PLUGIN_PATH = Path("claude-plugin/robotiq-connector")
PRIVACY_PATH = PLUGIN_PATH.parent / "PRIVACY.md"
MARKETPLACE_PATH = Path(".agents/plugins/marketplace.json")
REPOSITORY_SLUG = "robotiq/robotiq-sdk"
REPOSITORY_URL = f"https://github.com/{REPOSITORY_SLUG}"
LINKS = {
    "websiteURL": f"{REPOSITORY_URL}/tree/main/{PLUGIN_PATH.as_posix()}",
    "supportURL": f"{REPOSITORY_URL}/issues",
    "privacyPolicyURL": f"{REPOSITORY_URL}/blob/main/{PRIVACY_PATH.as_posix()}",
}
POLICY = {"installation": "AVAILABLE", "authentication": "ON_INSTALL"}
PLUGIN_ROOT = "${PLUGIN_ROOT}"
LAUNCHER_KEYS = {"type", "command", "args"}
SERVERS_KEYS = {"$schema", "mcpServers"}
SERVERS_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
MANIFEST_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
SHARED_FILES = ["pyproject.toml", "uv.lock", "server.py", "LICENSE", "assets/robotiq-logo.png"]
PLUGIN_FILES = {"plugin.json", "mcp.json", "README.md", program.SKILL_PATH.as_posix(), *SHARED_FILES}
MANIFEST_KEYS = {
    "$schema",
    "name",
    "version",
    "description",
    "author",
    "homepage",
    "repository",
    "license",
    "keywords",
    "extensions",
}
EXTENSION = "com.openai"
EXTENSION_KEYS = {"interface"}
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
NAME_LIMIT = 64
MARKETPLACE_NAME = re.compile(r"[A-Za-z0-9_-]+")
AUTHOR_KEYS = {"name", "email", "url"}
AUTHOR_LIMIT = 120
UNSUPPORTED = {"Cc", "Cf", "Zl", "Zp"}
SKILL_DESCRIPTION_LIMIT = 1024
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
TEXT_LIMITS = {"displayName": 30, "shortDescription": 30, "longDescription": 4000, "developerName": 80}
DESCRIPTION_LIMIT = 1024
KEYWORD_COUNT = 25
CAPABILITY_COUNT = 20
CAPABILITY_LIMIT = 120
CATEGORIES = (
    "Productivity",
    "Creativity",
    "Developer Tools",
    "Business & Operations",
    "Data & Analytics",
    "Communication",
    "Education & Research",
    "Security",
    "Finance",
    "Healthcare",
    "Travel",
    "Entertainment",
    "Other",
)
PROMPT_LIMIT = 128
PROMPT_COUNT = 3
ICONS = ("composerIcon", "logo")
ICON_SIZES = range(48, 4097)
HOSTS = [
    "files.pythonhosted.org",
    "releases.astral.sh",
    "astral.sh",
    "github.com",
    "release-assets.githubusercontent.com",
]
TOOLS = (
    "gripper_list_grippers",
    "gripper_configure",
    "gripper_get_state",
    "gripper_get_health",
    "gripper_open",
    "gripper_close",
    "gripper_move_to",
    "gripper_activate",
    "gripper_recover",
)
INSTALLERS = (
    "curl -LsSf https://astral.sh/uv/install.sh | sh",
    'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"',
)
OTHER_VENDORS = re.compile(r"\b(?:claude|anthropic)", re.IGNORECASE)
CODEX_VERSION = re.compile(r"(?<=Codex )\d+\.\d+\.\d+")


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str


def without_codex_version(text: str | None) -> str | None:
    return None if text is None else CODEX_VERSION.sub("", text)


def reuse(findings: list[Any]) -> list[Finding]:
    return [Finding(finding.rule, finding.message) for finding in findings]


def launcher_args() -> list[str]:
    return [word.replace(program.PLUGIN_ROOT, PLUGIN_ROOT) for word in program.LAUNCHER_ARGS]


def check_launcher(servers: Any) -> list[Finding]:
    findings = []
    if servers.get("$schema") != SERVERS_SCHEMA:
        findings.append(Finding("launcher", f"mcp.json must name its schema, {SERVERS_SCHEMA}"))
    findings.extend(
        Finding("launcher", f"mcp.json key '{key}' is not allowed") for key in sorted(set(servers) - SERVERS_KEYS)
    )
    entries = servers.get("mcpServers", {})
    if list(entries) != [program.SERVER]:
        return [*findings, Finding("launcher", f"the only server must be named {program.SERVER}")]
    server = entries[program.SERVER]
    if (
        set(server.keys()) != LAUNCHER_KEYS
        or server["type"] != "stdio"
        or server["command"] != program.LAUNCHER
        or server["args"] != launcher_args()
    ):
        findings.append(
            Finding(
                "launcher",
                f"the server must be of type stdio and run `{program.LAUNCHER} {' '.join(launcher_args())}` only",
            )
        )
    return findings


def check_shared(root: Path) -> list[Finding]:
    findings = []
    for name in SHARED_FILES:
        ours, theirs = root / PLUGIN_PATH / name, root / OTHER_PLUGIN_PATH / name
        if not ours.is_file():
            continue
        if not theirs.is_file():
            findings.append(
                Finding("shared", f"{OTHER_PLUGIN_PATH / name} is missing: {name} must be the same in both plugins")
            )
        elif ours.read_bytes() != theirs.read_bytes():
            findings.append(Finding("shared", f"{name} must be the same in {PLUGIN_PATH} and {OTHER_PLUGIN_PATH}"))
    return findings


def is_supported_text(value: str, multiline: bool = False) -> bool:
    return all((multiline and char == "\n") or unicodedata.category(char) not in UNSUPPORTED for char in value)


def is_plugin_name(name: Any) -> bool:
    return isinstance(name, str) and len(name) <= NAME_LIMIT and bool(NAME.fullmatch(name))


def is_author(author: Any) -> bool:
    return (
        isinstance(author, dict)
        and set(author) <= AUTHOR_KEYS
        and all(isinstance(value, str) for value in author.values())
        and 0 < len(author.get("name", "")) <= AUTHOR_LIMIT
    )


def check_manifest(manifest: Any) -> list[Finding]:
    findings = [
        Finding("manifest", f"plugin.json key '{key}' is not allowed") for key in sorted(set(manifest) - MANIFEST_KEYS)
    ]
    if manifest.get("$schema") != MANIFEST_SCHEMA:
        findings.append(Finding("manifest", f"plugin.json must name its schema, {MANIFEST_SCHEMA}"))
    version = manifest.get("version")
    if not is_plugin_name(manifest.get("name")):
        findings.append(
            Finding("manifest", f"name must be at most {NAME_LIMIT} lower case letters and digits, with single hyphens")
        )
    if not (isinstance(version, str) and VERSION.fullmatch(version)):
        findings.append(Finding("manifest", "version must be X.Y.Z"))
    description = manifest.get("description")
    if not (isinstance(description, str) and description.strip() and len(description) <= DESCRIPTION_LIMIT):
        findings.append(Finding("manifest", f"description must be 1 to {DESCRIPTION_LIMIT} characters"))
    keywords = manifest.get("keywords", [])
    if not (
        isinstance(keywords, list) and len(keywords) <= KEYWORD_COUNT and all(isinstance(k, str) for k in keywords)
    ):
        findings.append(Finding("manifest", f"keywords must be a list of at most {KEYWORD_COUNT} words"))
    if "homepage" in manifest and manifest["homepage"] != LINKS["websiteURL"]:
        findings.append(Finding("manifest", f"homepage must be {LINKS['websiteURL']}"))
    if not is_author(manifest.get("author")):
        findings.append(
            Finding(
                "manifest",
                f"author must hold a name of 1 to {AUTHOR_LIMIT} characters and at most an email and a url, all text",
            )
        )
    findings.extend(
        Finding("manifest", f"{key} must be text")
        for key in ("repository", "license")
        if key in manifest and not isinstance(manifest[key], str)
    )
    extensions = manifest.get("extensions", {})
    if set(extensions) != {EXTENSION}:
        findings.append(Finding("manifest", f"extensions must hold only {EXTENSION}"))
    else:
        keys = set(extensions[EXTENSION])
        if keys != EXTENSION_KEYS:
            findings.append(
                Finding("manifest", f"extensions.{EXTENSION} must hold only {', '.join(sorted(EXTENSION_KEYS))}")
            )
    return findings


def check_interface(interface: Any) -> list[Finding]:
    findings = []
    for field, limit in TEXT_LIMITS.items():
        value = interface.get(field)
        if not (
            isinstance(value, str)
            and value.strip()
            and len(value) <= limit
            and is_supported_text(value, field == "longDescription")
        ):
            findings.append(
                Finding(
                    "interface",
                    f"{field} must be 1 to {limit} characters, not only spaces, with no control or invisible character",
                )
            )
    findings.extend(check_capabilities(interface.get("capabilities", [])))
    if interface.get("category") not in CATEGORIES:
        findings.append(Finding("interface", f"category must be one of {', '.join(CATEGORIES)}"))
    findings.extend(
        Finding("interface", f"{field} must be {link}") for field, link in LINKS.items() if interface.get(field) != link
    )
    return [*findings, *check_prompts(interface.get("defaultPrompt", []))]


def check_capabilities(capabilities: Any) -> list[Finding]:
    if (
        isinstance(capabilities, list)
        and len(capabilities) <= CAPABILITY_COUNT
        and all(
            isinstance(entry, str) and entry.strip() and len(entry) <= CAPABILITY_LIMIT and is_supported_text(entry)
            for entry in capabilities
        )
    ):
        return []
    return [
        Finding(
            "interface",
            f"capabilities must be at most {CAPABILITY_COUNT} lines of text of 1 to {CAPABILITY_LIMIT} characters",
        )
    ]


def check_prompts(declared: Any) -> list[Finding]:
    prompts = [declared] if isinstance(declared, str) else declared
    if not (
        isinstance(prompts, list)
        and len(prompts) <= PROMPT_COUNT
        and all(
            isinstance(prompt, str)
            and prompt.strip()
            and len(prompt) <= PROMPT_LIMIT
            and is_supported_text(prompt)
            and "@" not in prompt
            for prompt in prompts
        )
    ):
        return [
            Finding(
                "interface",
                f"defaultPrompt must hold at most {PROMPT_COUNT} prompts of 1 to {PROMPT_LIMIT} characters, "
                "each on one line and without an @ mention",
            )
        ]
    normalised = [unicodedata.normalize("NFKC", " ".join(prompt.split())) for prompt in prompts]
    if len(set(normalised)) != len(normalised):
        return [Finding("interface", "defaultPrompt must not hold the same prompt twice")]
    return []


def check_icon(plugin: Path, field: str, declared: Any) -> list[Finding]:
    if not isinstance(declared, str) or not declared.startswith("./") or ".." in Path(declared).parts:
        return [Finding("icon", f"{field} must be a path inside the plugin that starts with ./ and has no ..")]
    try:
        data = (plugin / declared).read_bytes()
    except OSError:
        return [Finding("icon", f"{field}: {declared} does not exist")]
    if not data.startswith(program.PNG_SIGNATURE) or len(data) < 24:
        return [Finding("icon", f"{field}: {declared} is not a PNG")]
    width, height = struct.unpack(">II", data[16:24])
    if width != height or width not in ICON_SIZES:
        return [Finding("icon", f"{field}: {declared} is {width}x{height}: it must be square, 48 to 4096 pixels")]
    return []


def check_names(marketplace: Any, manifest: Any, interface: Any) -> list[Finding]:
    findings = []
    name = marketplace.get("name")
    if not (isinstance(name, str) and MARKETPLACE_NAME.fullmatch(name)):
        findings.append(Finding("names", "the marketplace name must be letters, digits, _ and -"))
    display = marketplace.get("interface", {})
    if not (isinstance(display, dict) and isinstance(display.get("displayName", ""), str)):
        findings.append(Finding("names", "a displayName in the marketplace interface must be text"))
    entries = marketplace.get("plugins", [])
    if len(entries) != 1:
        return [*findings, Finding("names", "the marketplace must list exactly one plugin")]
    entry = entries[0]
    if entry.get("policy") != POLICY:
        findings.append(Finding("names", f"the marketplace entry policy must be {POLICY}"))
    if entry.get("name") != manifest.get("name"):
        findings.append(Finding("names", "the marketplace entry name differs from the plugin name"))
    if entry.get("source") != {"source": "local", "path": f"./{PLUGIN_PATH.as_posix()}"}:
        findings.append(Finding("names", f"the marketplace entry must be a local source at ./{PLUGIN_PATH.as_posix()}"))
    if (
        isinstance(interface, dict)
        and isinstance(interface.get("category"), str)
        and entry.get("category") != interface["category"]
    ):
        findings.append(Finding("names", "the marketplace entry category differs from the plugin category"))
    return findings


def check_wording(texts: dict[str, str | None]) -> list[Finding]:
    return [
        Finding(
            "wording",
            f"{name} names '{match.group(0)}': the text of this plugin must not name another vendor's product",
        )
        for name, text in texts.items()
        if text is not None and (match := OTHER_VENDORS.search(text))
    ]


def check_install_commands(text: str | None, marketplace: Any, manifest: Any) -> list[Finding]:
    name, plugin = marketplace.get("name"), manifest.get("name")
    if text is None or not (isinstance(name, str) and name and is_plugin_name(plugin)):
        return []
    commands = [
        f"codex plugin marketplace add {REPOSITORY_SLUG}",
        f"codex plugin add {plugin}@{name}",
        f"codex plugin marketplace upgrade {name}",
        f"codex plugin remove {plugin}@{name}",
        f"codex plugin marketplace remove {name}",
    ]
    return [
        Finding("readme", f"the README must give the command `{command}`")
        for command in commands
        if command not in text
    ]


def check_skill_header(text: str | None) -> list[Finding]:
    if text is None:
        return []
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        return [Finding("skill", "the setup skill must start with a header between two --- lines")]
    header = lines[1 : lines.index("---", 1)]
    fields = dict(line.split(": ", 1) for line in header if ": " in line)
    findings = []
    if fields.get("name") != program.SKILL_PATH.parent.name:
        findings.append(Finding("skill", f"the setup skill header must name it {program.SKILL_PATH.parent.name}"))
    description = fields.get("description", "")
    if not description.strip() or len(description) > SKILL_DESCRIPTION_LIMIT:
        findings.append(
            Finding(
                "skill", f"the setup skill header must have a description of 1 to {SKILL_DESCRIPTION_LIMIT} characters"
            )
        )
    return findings


def check_stated(text: str | None, rule: str, name: str) -> list[Finding]:
    if text is None:
        return []
    return [Finding(rule, f"{name} must give {item}") for item in (*TOOLS, *INSTALLERS) if item not in text]


def check_hosts(texts: dict[str, str | None]) -> list[Finding]:
    return [
        Finding("hosts", f"{host} is reached by the plugin but not named in {name}")
        for name, text in texts.items()
        if text is not None
        for host in HOSTS
        if not re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w-])", text)
    ]


def check_files(root: Path, tracked: list[str]) -> list[Finding]:
    prefix = f"{PLUGIN_PATH.as_posix()}/"
    inside = {name[len(prefix) :] for name in tracked if name.startswith(prefix)}
    findings = [
        Finding("files", f"{name} is not allowed in the plugin folder") for name in sorted(inside - PLUGIN_FILES)
    ]
    findings += [Finding("files", f"{name} is missing or not tracked by git") for name in sorted(PLUGIN_FILES - inside)]
    for name in sorted(inside & PLUGIN_FILES):
        findings.extend(reuse(program.check_file(root / PLUGIN_PATH / name, name)))
    findings.extend(reuse(program.check_file(root / MARKETPLACE_PATH, MARKETPLACE_PATH.as_posix())))
    return findings


def check_repository(root: Path, tracked: list[str] | None = None) -> list[Finding]:
    plugin = root / PLUGIN_PATH
    try:
        marketplace = program.load(root / MARKETPLACE_PATH)
        manifest = program.load(plugin / "plugin.json")
        servers = program.load(plugin / "mcp.json")
        project = tomllib.loads((plugin / "pyproject.toml").read_text(encoding="utf-8"))
        files = program.tracked_files(root) if tracked is None else tracked
    except subprocess.CalledProcessError as error:
        return [Finding("structure", (error.stderr or "").strip() or str(error))]
    except (OSError, ValueError) as error:
        return [Finding("structure", str(error))]
    readme = program.read_text(plugin / "README.md")
    skill = program.read_text(plugin / program.SKILL_PATH)
    privacy = program.read_text(root / PRIVACY_PATH)
    try:
        pin = program.locked_pin(project)
        extension = manifest.get("extensions", {}).get(EXTENSION, {})
        listed = "interface" in extension
        interface = extension.get("interface")
        return [
            *([] if privacy is not None else [Finding("files", f"{PRIVACY_PATH} is missing")]),
            *check_launcher(servers),
            *check_shared(root),
            *check_manifest(manifest),
            *(check_interface(interface) if listed else []),
            *(finding for field in ICONS if listed for finding in check_icon(plugin, field, interface.get(field))),
            *check_names(marketplace, manifest, interface),
            *check_wording(
                {
                    "plugin.json": program.read_text(plugin / "plugin.json"),
                    "the README": readme,
                    "the setup skill": skill,
                    "PRIVACY.md": privacy,
                    "marketplace.json": program.read_text(root / MARKETPLACE_PATH),
                }
            ),
            *reuse(program.check_pin_stated(pin, readme, "readme", "the README")),
            *reuse(program.check_pin_stated(pin, skill, "skill", "the setup skill", required=False)),
            *reuse(program.check_command_stated(readme)),
            *check_install_commands(readme, marketplace, manifest),
            *check_skill_header(skill),
            *check_stated(readme, "readme", "the README"),
            *check_stated(skill, "skill", "the setup skill"),
            *reuse(program.check_uv_floor(without_codex_version(readme), "the README")),
            *reuse(program.check_uv_floor(without_codex_version(skill), "the setup skill")),
            *reuse(program.check_notice_quoted(pin, readme, root)),
            *check_hosts({"the README": readme, "PRIVACY.md": privacy}),
            *check_files(root, files),
        ]
    except (AttributeError, TypeError, KeyError, ValueError) as error:
        return [Finding("structure", f"a file holds a value of the wrong type: {error}")]


def main(argv: Sequence[str] = ()) -> int:
    parser = argparse.ArgumentParser(description="Check the OpenAI plugin's files, manifest and listing text.")
    parser.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    findings = check_repository(root)
    for finding in findings:
        print(f"{finding.rule}: {finding.message}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
