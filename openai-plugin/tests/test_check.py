# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import contextlib
import io
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import check

REPOSITORY = Path(__file__).resolve().parents[2]

HOSTS = [
    "files.pythonhosted.org",
    "releases.astral.sh",
    "astral.sh",
    "github.com",
    "release-assets.githubusercontent.com",
]
WEBSITE = "https://github.com/robotiq/robotiq-sdk/tree/main/openai-plugin/robotiq-connector"
HOSTS_TEXT = "It reaches " + ", ".join(HOSTS) + ".\n"
ROOT = "${PLUGIN_ROOT}"
ARGS = [
    "run",
    "--directory",
    ROOT,
    "--project",
    ROOT,
    "--frozen",
    "--isolated",
    "--no-dev",
    "--no-build",
    "--no-config",
    "--no-python-downloads",
    f"{ROOT}/server.py",
]
SERVERS = {
    "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
    "mcpServers": {"gripper": {"type": "stdio", "command": "uv", "args": ARGS}},
}
INTERFACE = {
    "displayName": "Robotiq Gripper Connector",
    "shortDescription": "Drive a Robotiq 2F gripper",
    "longDescription": "Open, close, move and read a Robotiq 2F gripper connected to your computer by USB.",
    "developerName": "Robotiq",
    "category": "Developer Tools",
    "capabilities": ["Move a gripper", "Read a gripper"],
    "websiteURL": WEBSITE,
    "supportURL": "https://github.com/robotiq/robotiq-sdk/issues",
    "privacyPolicyURL": "https://github.com/robotiq/robotiq-sdk/blob/main/openai-plugin/PRIVACY.md",
    "defaultPrompt": ["What is the gripper's opening right now?"],
    "composerIcon": "./assets/robotiq-logo.png",
    "logo": "./assets/robotiq-logo.png",
}
MANIFEST = {
    "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
    "name": "robotiq-connector",
    "version": "0.1.0",
    "description": "Let the model open, close, move and read a Robotiq 2F gripper connected by USB.",
    "author": {"name": "Robotiq"},
    "homepage": WEBSITE,
    "repository": "https://github.com/robotiq/robotiq-sdk",
    "license": "BSD-3-Clause",
    "keywords": ["robotiq", "gripper"],
    "extensions": {"com.openai": {"interface": INTERFACE}},
}
MARKETPLACE = {
    "name": "robotiq-plugins-openai",
    "interface": {"displayName": "Robotiq plugins"},
    "plugins": [
        {
            "name": "robotiq-connector",
            "source": {"source": "local", "path": "./openai-plugin/robotiq-connector"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Developer Tools",
        }
    ],
}
SHARED = {
    "pyproject.toml": (
        b'[project]\nname = "robotiq-connector"\nversion = "0.0.0"\nrequires-python = ">=3.12"\n'
        b'dependencies = ["robotiq-mcp==3.2.0"]\n'
    ),
    "uv.lock": b"version = 1\n",
    "server.py": b"from robotiq_mcp.server import main\n\nmain()\n",
    "LICENSE": b"BSD 3-Clause License\n",
}
FLOOR_TEXT = f"It needs uv {check.program.UV_FLOOR} or later.\n"
COMMAND_TEXT = f"It starts {check.program.launcher_command()}.\n"
INSTALL_TEXT = (
    "codex plugin marketplace add robotiq/robotiq-sdk\n"
    "codex plugin add robotiq-connector@robotiq-plugins-openai\n"
    "codex plugin marketplace upgrade robotiq-plugins-openai\n"
    "codex plugin remove robotiq-connector@robotiq-plugins-openai\n"
    "codex plugin marketplace remove robotiq-plugins-openai\n"
)
TOOLS = [
    "gripper_list_grippers",
    "gripper_configure",
    "gripper_get_state",
    "gripper_get_health",
    "gripper_open",
    "gripper_close",
    "gripper_move_to",
    "gripper_activate",
    "gripper_recover",
]
INSTALLERS = [
    "curl -LsSf https://astral.sh/uv/install.sh | sh",
    'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"',
]
TOOLS_TEXT = "It has " + ", ".join(TOOLS) + ".\n"
INSTALLERS_TEXT = "\n".join(INSTALLERS) + "\n"
README = (
    "Let the model drive a gripper. It pins robotiq-mcp==3.2.0. "
    f"{INSTALL_TEXT}{COMMAND_TEXT}{FLOOR_TEXT}{HOSTS_TEXT}{TOOLS_TEXT}{INSTALLERS_TEXT}"
)
SKILL_BODY = f"Check that uv {check.program.UV_FLOOR} or later is installed.\n{TOOLS_TEXT}{INSTALLERS_TEXT}"
SKILL = f"---\nname: gripper-setup\ndescription: Set up the Robotiq gripper tools.\n---\n\n{SKILL_BODY}"
NOTICE = "This is a gripper. Keep clear of the fingers."
BACKEND = 'SAFETY_NOTICE = (\n    "This is a gripper. "\n    "Keep clear of the fingers."\n)\n'


CATEGORIES = [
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
]


def png(width: int, height: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = (b"\x00" + b"\x00" * width) * height
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


LOGO = png(512, 512)


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def update_json(path: Path, change: Callable[[Any], None]) -> None:
    data = json.loads(path.read_text())
    change(data)
    write_json(path, data)


def write_tree(root: Path) -> None:
    claude = root / "claude-plugin" / "robotiq-connector"
    plugin = root / "openai-plugin" / "robotiq-connector"
    for folder in (claude, plugin):
        for name, content in SHARED.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(content)
        (folder / "assets").mkdir()
        (folder / "assets" / "robotiq-logo.png").write_bytes(LOGO)
    write_json(root / ".agents" / "plugins" / "marketplace.json", MARKETPLACE)
    write_json(plugin / "plugin.json", MANIFEST)
    write_json(plugin / "mcp.json", SERVERS)
    (plugin / "skills" / "gripper-setup").mkdir(parents=True)
    (plugin / "skills" / "gripper-setup" / "SKILL.md").write_text(SKILL)
    (plugin / "README.md").write_text(README)
    (root / "openai-plugin" / "PRIVACY.md").write_text(HOSTS_TEXT)


class RepositoryTest(unittest.TestCase):
    def test_the_repository_passes_every_check(self) -> None:
        self.assertEqual(check.check_repository(REPOSITORY), [])


class MainTest(unittest.TestCase):
    def run_main(self, findings: list[check.Finding]) -> tuple[int, str]:
        output = io.StringIO()
        with (
            mock.patch.object(check, "check_repository", return_value=findings),
            contextlib.redirect_stdout(output),
        ):
            return check.main(), output.getvalue()

    def test_the_checks_run_on_the_repository_root(self) -> None:
        with mock.patch.object(check, "check_repository", return_value=[]) as checked:
            check.main()
        checked.assert_called_once_with(REPOSITORY)


class CheckTest(unittest.TestCase):
    def build(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.claude = self.root / "claude-plugin" / "robotiq-connector"
        self.plugin = self.root / "openai-plugin" / "robotiq-connector"
        self.manifest = self.plugin / "plugin.json"
        self.servers = self.plugin / "mcp.json"
        self.marketplace = self.root / ".agents" / "plugins" / "marketplace.json"
        write_tree(self.root)

    def files(self) -> list[str]:
        return sorted(
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file() or path.is_symlink()
        )

    def rules(self) -> set[str]:
        return {finding.rule for finding in check.check_repository(self.root, self.files())}

    def expect(self, rule: str, mutations: dict[str, Callable[[], None]]) -> None:
        for label, mutate in mutations.items():
            with self.subTest(label):
                self.build()
                mutate()
                self.assertEqual(self.rules(), {rule})

    def set_server(self, **changes: object) -> Callable[[], None]:
        return lambda: update_json(self.servers, lambda data: data["mcpServers"]["gripper"].update(changes))

    def set_manifest(self, change: Callable[[Any], None]) -> Callable[[], None]:
        return lambda: update_json(self.manifest, change)

    def set_interface(self, **changes: object) -> Callable[[], None]:
        return self.set_manifest(lambda data: data["extensions"]["com.openai"]["interface"].update(changes))

    def set_marketplace(self, change: Callable[[Any], None]) -> Callable[[], None]:
        return lambda: update_json(self.marketplace, change)

    def set_category(self, category: str) -> None:
        self.set_interface(category=category)()
        self.set_marketplace(lambda data: data["plugins"][0].update(category=category))()

    def rename(self, name: object) -> Callable[[], None]:
        def apply() -> None:
            self.set_manifest(lambda data: data.update(name=name))()
            self.set_marketplace(lambda data: data["plugins"][0].update(name=name))()

        return apply

    def write(self, path: str, content: bytes | str, under: str = "plugin") -> Callable[[], None]:
        def apply() -> None:
            target = {"plugin": self.plugin, "claude": self.claude, "root": self.root}[under] / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content if isinstance(content, bytes) else content.encode())

        return apply

    def test_a_valid_tree_has_no_findings(self) -> None:
        self.build()
        self.assertEqual(self.rules(), set())

    def test_the_launcher_is_uv_run_with_the_fixed_options(self) -> None:
        self.expect(
            "launcher",
            {
                "other command": self.set_server(command="uvx"),
                "no arguments": self.set_server(args=[]),
                "a dropped option": self.set_server(args=[arg for arg in ARGS if arg != "--frozen"]),
                "an added option": self.set_server(args=[*ARGS[:-1], "--python", "3.12", ARGS[-1]]),
                "options in another order": self.set_server(args=[ARGS[0], *ARGS[3:5], *ARGS[1:3], *ARGS[5:]]),
                "another script": self.set_server(args=[*ARGS[:-1], f"{ROOT}/other.py"]),
                "another root variable": self.set_server(args=[a.replace(ROOT, "${CLAUDE_PLUGIN_ROOT}") for a in ARGS]),
                "no transport type": lambda: update_json(
                    self.servers, lambda data: data["mcpServers"]["gripper"].pop("type")
                ),
                "another transport type": self.set_server(type="http"),
            },
        )

    def test_the_launcher_has_no_key_beyond_type_command_and_args(self) -> None:
        self.expect(
            "launcher",
            {
                "a working directory": self.set_server(cwd=ROOT),
                "an environment": self.set_server(env={"ROBOTIQ_GRIPPER_SIMULATED": "1"}),
                "a start timeout": self.set_server(startup_timeout_sec=60),
                "a tool timeout": self.set_server(tool_timeout_sec=60),
                "a camel case timeout": self.set_server(startupTimeoutSec=60),
                "a timeout": self.set_server(timeout=60),
            },
        )

    def test_the_servers_file_holds_only_its_schema_and_the_servers(self) -> None:
        self.expect(
            "launcher",
            {
                "a top level start timeout": lambda: update_json(
                    self.servers, lambda d: d.update(startup_timeout_sec=60)
                ),
                "a top level environment": lambda: update_json(self.servers, lambda d: d.update(env={"A": "1"})),
                "a top level extension": lambda: update_json(
                    self.servers, lambda d: d.update(extensions={"com.openai": {"startup_timeout_sec": 60}})
                ),
                "a second list of servers": lambda: update_json(
                    self.servers, lambda d: d.update(servers=d["mcpServers"])
                ),
            },
        )

    def test_the_launcher_options_are_the_ones_of_the_other_plugin(self) -> None:
        with mock.patch.object(check.program, "LAUNCHER_ARGS", [*check.program.LAUNCHER_ARGS, "--offline"]):
            self.assertEqual(check.launcher_args()[-1], "--offline")
        self.assertEqual(
            check.launcher_args(),
            [word.replace("${CLAUDE_PLUGIN_ROOT}", ROOT) for word in check.program.LAUNCHER_ARGS],
        )

    def test_the_launcher_names_the_server_gripper_and_has_no_other_server(self) -> None:
        self.expect(
            "launcher",
            {
                "another name": lambda: update_json(
                    self.servers, lambda d: d.update(mcpServers={"robot": d["mcpServers"]["gripper"]})
                ),
                "a second server": lambda: update_json(
                    self.servers, lambda d: d["mcpServers"].update(other=d["mcpServers"]["gripper"])
                ),
                "no server": lambda: update_json(self.servers, lambda d: d.update(mcpServers={})),
            },
        )

    def test_the_servers_file_names_its_schema(self) -> None:
        self.expect(
            "launcher",
            {
                "no schema": lambda: update_json(self.servers, lambda d: d.pop("$schema")),
                "another schema": lambda: update_json(self.servers, lambda d: d.update({"$schema": "x"})),
            },
        )

    def test_the_program_files_are_the_ones_of_the_other_plugin(self) -> None:
        self.expect(
            "shared",
            {
                "another project file": self.write("pyproject.toml", SHARED["pyproject.toml"] + b"\n"),
                "another lock": self.write("uv.lock", b"version = 2\n"),
                "another script": self.write("server.py", b"print(1)\n"),
                "another licence": self.write("LICENSE", b"MIT\n"),
                "another logo": self.write("assets/robotiq-logo.png", png(1024, 1024)),
                "a changed lock in the other plugin": self.write("uv.lock", b"version = 2\n", under="claude"),
            },
        )

    def test_a_program_file_missing_from_the_other_plugin_is_reported(self) -> None:
        self.build()
        (self.claude / "uv.lock").unlink()
        self.assertEqual(self.rules(), {"shared"})

    def test_the_plugin_folder_holds_exactly_the_allowed_files(self) -> None:
        self.expect(
            "files",
            {
                "an extra file": self.write("notes.txt", "x"),
                "a claude manifest": self.write(".claude-plugin/plugin.json", "{}"),
                "a claude servers file": self.write(".mcp.json", "{}"),
                "an extra asset": self.write("assets/other.png", LOGO),
                "an extra skill": self.write("skills/other/SKILL.md", SKILL),
                "no readme": lambda: (self.plugin / "README.md").unlink(),
                "no skill": lambda: (self.plugin / "skills" / "gripper-setup" / "SKILL.md").unlink(),
                "no licence": lambda: (self.plugin / "LICENSE").unlink(),
            },
        )

    def test_a_symbolic_link_is_refused(self) -> None:
        self.build()
        (self.root / "readme-copy.md").write_text(README)
        (self.plugin / "README.md").unlink()
        (self.plugin / "README.md").symlink_to(self.root / "readme-copy.md")
        self.assertEqual(self.rules(), {"files"})

    def test_a_marketplace_file_that_is_a_symbolic_link_is_refused(self) -> None:
        self.build()
        copy = self.root / "marketplace-copy.json"
        copy.write_text(self.marketplace.read_text())
        self.marketplace.unlink()
        self.marketplace.symlink_to(copy)
        self.assertEqual(self.rules(), {"files"})

    def test_a_file_that_is_binary_or_large_is_refused(self) -> None:
        self.expect(
            "files",
            {
                "binary readme": self.write("README.md", b"\xff\xfe\x00\x01"),
                "large readme": self.write("README.md", README + "x" * 256 * 1024),
            },
        )

    def test_no_file_holds_a_credential(self) -> None:
        self.build()
        self.write("README.md", README + "AKIA" + "A" * 16)()
        self.assertEqual(self.rules(), {"secrets"})

    def test_the_manifest_holds_only_the_portable_keys_and_the_openai_extension(self) -> None:
        self.expect(
            "manifest",
            {
                "a display name": self.set_manifest(lambda d: d.update(displayName="Robotiq")),
                "an icon": self.set_manifest(lambda d: d.update(icon="./assets/robotiq-logo.png")),
                "a network list": self.set_manifest(lambda d: d.update(network={"hosts": HOSTS})),
                "a support url": self.set_manifest(lambda d: d.update(supportUrl="https://example.com")),
                "options": self.set_manifest(lambda d: d.update(userConfig={})),
                "another extension": self.set_manifest(lambda d: d["extensions"].update({"io.example": {}})),
                "hooks": self.set_manifest(lambda d: d["extensions"]["com.openai"].update(hooks="./hooks.json")),
                "apps": self.set_manifest(lambda d: d["extensions"]["com.openai"].update(apps="./.app.json")),
                "no schema": self.set_manifest(lambda d: d.pop("$schema")),
                "another schema": self.set_manifest(lambda d: d.update({"$schema": "x"})),
                "no extension": self.set_manifest(lambda d: d.pop("extensions")),
                "an extension without an interface": self.set_manifest(
                    lambda d: d["extensions"].update({"com.openai": {}})
                ),
                "a list of servers": self.set_manifest(lambda d: d.update(mcpServers="./mcp.json")),
                "a list of skills": self.set_manifest(lambda d: d.update(skills="./skills")),
                "commands": self.set_manifest(lambda d: d.update(commands="./commands")),
                "agents": self.set_manifest(lambda d: d.update(agents="./agents")),
                "an interface beside the extension": self.set_manifest(lambda d: d.update(interface={})),
                "skills in the extension": self.set_manifest(
                    lambda d: d["extensions"]["com.openai"].update(skills="./s")
                ),
                "servers in the extension": self.set_manifest(
                    lambda d: d["extensions"]["com.openai"].update(mcpServers="./m")
                ),
            },
        )

    def test_the_name_and_the_version_are_well_formed(self) -> None:
        self.expect(
            "manifest",
            {
                "an upper case name": self.rename("Robotiq-Connector"),
                "a double hyphen": self.rename("robotiq--connector"),
                "a long name": self.rename("a" * 65),
                "no version": self.set_manifest(lambda d: d.pop("version")),
                "a version that is not semver": self.set_manifest(lambda d: d.update(version="1.0")),
                "no description": self.set_manifest(lambda d: d.pop("description")),
                "no author name": self.set_manifest(lambda d: d.update(author={})),
                "a description of spaces": self.set_manifest(lambda d: d.update(description="   ")),
                "a version with a pre-release": self.set_manifest(lambda d: d.update(version="1.0.0-rc1")),
                "a version with a v": self.set_manifest(lambda d: d.update(version="v1.0.0")),
                "a version of four numbers": self.set_manifest(lambda d: d.update(version="1.0.0.0")),
                "an empty name": self.rename(""),
                "a name that is not text": self.rename(5),
                "a leading hyphen": self.rename("-robotiq"),
                "a trailing hyphen": self.rename("robotiq-"),
                "an underscore": self.rename("robotiq_connector"),
            },
        )

    def test_the_manifest_text_respects_the_limits(self) -> None:
        self.expect(
            "manifest",
            {
                "a long description": self.set_manifest(lambda d: d.update(description="a" * 1025)),
                "too many keywords": self.set_manifest(lambda d: d.update(keywords=["a"] * 26)),
                "keywords that are not a list": self.set_manifest(lambda d: d.update(keywords="robotiq")),
                "a keyword that is not text": self.set_manifest(lambda d: d.update(keywords=[1])),
                "a homepage over http": self.set_manifest(lambda d: d.update(homepage="http://example.com")),
                "a homepage that is not the website": self.set_manifest(
                    lambda d: d.update(homepage="https://example.com")
                ),
            },
        )

    def test_the_homepage_and_the_repository_may_be_left_out(self) -> None:
        self.build()
        self.set_manifest(lambda d: d.pop("homepage"))()
        self.set_manifest(lambda d: d.pop("repository"))()
        self.assertEqual(self.rules(), set())

    def test_the_manifest_description_may_sit_exactly_on_the_limit(self) -> None:
        self.build()
        self.set_manifest(lambda d: d.update(description="a" * 1024, keywords=["a"] * 25))()
        self.assertEqual(self.rules(), set())

    def test_the_listing_text_respects_the_lengths(self) -> None:
        self.expect(
            "interface",
            {
                "a long display name": self.set_interface(displayName="a" * 31),
                "a long short description": self.set_interface(shortDescription="a" * 31),
                "no short description": lambda: self.set_manifest(
                    lambda d: d["extensions"]["com.openai"]["interface"].pop("shortDescription")
                )(),
                "a long description": self.set_interface(longDescription="a" * 4001),
                "a long developer name": self.set_interface(developerName="a" * 81),
                "no category": lambda: self.set_manifest(
                    lambda d: d["extensions"]["com.openai"]["interface"].pop("category")
                )(),
                "four prompts": self.set_interface(defaultPrompt=["a", "b", "c", "d"]),
                "a long prompt": self.set_interface(defaultPrompt=["a" * 129]),
                "a prompt that is not text": self.set_interface(defaultPrompt=[1]),
                "a display name that is not text": self.set_interface(displayName=5),
            },
        )

    def test_the_listing_text_keeps_to_the_limits_of_the_listing(self) -> None:
        self.expect(
            "interface",
            {
                "twenty-one capabilities": self.set_interface(capabilities=[f"c{n}" for n in range(21)]),
                "an empty capability": self.set_interface(capabilities=["a", ""]),
                "a long capability": self.set_interface(capabilities=["a" * 121]),
                "a capability on two lines": self.set_interface(capabilities=["a\nb"]),
                "a capability of spaces": self.set_interface(capabilities=["   "]),
                "a capability that is not text": self.set_interface(capabilities=[1]),
                "a prompt of spaces": self.set_interface(defaultPrompt=["   "]),
                "prompts that are a number": self.set_interface(defaultPrompt=5),
                "a prompt that differs only in width": self.set_interface(
                    defaultPrompt=["Open it", "\uff2f\uff50\uff45\uff4e it"]
                ),
                "capabilities that are not a list": self.set_interface(capabilities="a"),
                "a display name on two lines": self.set_interface(displayName="a\nb"),
                "a short description of spaces": self.set_interface(shortDescription="   "),
                "a prompt on two lines": self.set_interface(defaultPrompt=["a\nb"]),
                "a prompt that mentions a server": self.set_interface(defaultPrompt=["Ask @gripper to open"]),
                "the same prompt twice": self.set_interface(defaultPrompt=["Open it", " Open   it "]),
            },
        )

    def test_a_single_prompt_may_be_given_as_text(self) -> None:
        self.build()
        self.set_interface(defaultPrompt="What is the opening?")()
        self.assertEqual(self.rules(), set())

    def test_the_listing_text_may_sit_exactly_on_the_lengths(self) -> None:
        self.build()
        self.set_interface(
            displayName="a" * 30, shortDescription="a" * 30, longDescription="a" * 4000, developerName="a" * 80
        )()
        self.assertEqual(self.rules(), set())

    def test_the_category_is_one_of_the_thirteen(self) -> None:
        for category in CATEGORIES:
            with self.subTest(category):
                self.build()
                self.set_category(category)
                self.assertEqual(self.rules(), set())
        self.build()
        self.set_category("Robotics")
        self.assertEqual(self.rules(), {"interface"})

    def test_the_listing_links_are_the_pages_of_the_repository(self) -> None:
        self.expect(
            "interface",
            {
                "a website over http": self.set_interface(websiteURL="http://example.com"),
                "a support page over http": self.set_interface(supportURL="http://example.com"),
                "a privacy policy over http": self.set_interface(privacyPolicyURL="http://example.com"),
                "a link with credentials": self.set_interface(websiteURL="https://user:pass@example.com"),
                "a long link": self.set_interface(websiteURL="https://example.com/" + "a" * 1024),
                "another website": self.set_interface(websiteURL="https://example.com"),
                "another support page": self.set_interface(supportURL="https://github.com/robotiq/other/issues"),
                "another privacy policy": self.set_interface(
                    privacyPolicyURL="https://github.com/robotiq/robotiq-sdk/blob/main/README.md"
                ),
                "a link with a space": self.set_interface(websiteURL=f"{WEBSITE} "),
                "a link with a bad port": self.set_interface(websiteURL="https://github.com:99999999/x"),
                "a link that is not a link": self.set_interface(websiteURL="https://[::1"),
                "no privacy policy": lambda: self.set_manifest(
                    lambda d: d["extensions"]["com.openai"]["interface"].pop("privacyPolicyURL")
                )(),
            },
        )

    def test_the_icons_are_square_pngs_of_a_usable_size_inside_the_plugin(self) -> None:
        self.expect(
            "icon",
            {
                "no logo": lambda: self.set_manifest(
                    lambda d: d["extensions"]["com.openai"]["interface"].pop("logo")
                )(),
                "no composer icon": lambda: self.set_manifest(
                    lambda d: d["extensions"]["com.openai"]["interface"].pop("composerIcon")
                )(),
                "a path without the dot": self.set_interface(logo="assets/robotiq-logo.png"),
                "a path that leaves the plugin": self.set_interface(logo="./../README.md"),
                "a missing file": self.set_interface(logo="./assets/missing.png"),
                "not a png": self.set_interface(logo="./README.md"),
            },
        )

    def test_a_logo_that_is_not_square_or_is_out_of_range_is_refused(self) -> None:
        for label, (width, height) in {
            "wide": (512, 256),
            "small": (47, 47),
            "large": (4097, 4097),
        }.items():
            with self.subTest(label):
                self.build()
                data = png(width, height)
                self.write("assets/robotiq-logo.png", data)()
                self.write("assets/robotiq-logo.png", data, under="claude")()
                self.assertEqual(self.rules(), {"icon"})

    def test_the_marketplace_points_at_the_plugin(self) -> None:
        self.expect(
            "names",
            {
                "another entry name": self.set_marketplace(lambda d: d["plugins"][0].update(name="other")),
                "another source path": self.set_marketplace(
                    lambda d: d["plugins"][0]["source"].update(path="./openai-plugin")
                ),
                "another source kind": self.set_marketplace(lambda d: d["plugins"][0]["source"].update(source="git")),
                "a second plugin": self.set_marketplace(lambda d: d["plugins"].append(d["plugins"][0])),
                "no plugin": self.set_marketplace(lambda d: d.update(plugins=[])),
                "another category": self.set_marketplace(lambda d: d["plugins"][0].update(category="Productivity")),
                "no marketplace name": self.set_marketplace(lambda d: d.pop("name")),
            },
        )

    def test_the_marketplace_entry_is_available_and_authenticates_on_install(self) -> None:
        self.expect(
            "names",
            {
                "no policy": self.set_marketplace(lambda d: d["plugins"][0].pop("policy")),
                "an entry that cannot be installed": self.set_marketplace(
                    lambda d: d["plugins"][0]["policy"].update(installation="NOT_AVAILABLE")
                ),
                "another authentication": self.set_marketplace(
                    lambda d: d["plugins"][0]["policy"].update(authentication="x")
                ),
            },
        )

    def test_the_text_of_the_plugin_does_not_name_another_vendors_product(self) -> None:
        self.expect(
            "wording",
            {
                "readme": self.write("README.md", README + "Use Claude Code.\n"),
                "skill": self.write("skills/gripper-setup/SKILL.md", SKILL + "Ask Anthropic.\n"),
                "manifest description": self.set_manifest(lambda d: d.update(description="Let Claude move a gripper.")),
                "listing text": self.set_interface(longDescription="Works with claude."),
                "privacy policy": self.write("openai-plugin/PRIVACY.md", HOSTS_TEXT + "CLAUDE.\n", under="root"),
                "marketplace": self.set_marketplace(lambda d: d["interface"].update(displayName="Plugins for Claude")),
            },
        )

    def test_a_word_that_only_contains_a_vendor_name_is_not_a_vendor_name(self) -> None:
        self.build()
        self.write("README.md", README + "A philanthropic gift.\n")()
        self.assertEqual(self.rules(), set())

    def test_the_readme_gives_the_commands_that_add_this_marketplace_and_plugin(self) -> None:
        self.expect(
            "readme",
            {
                "another repository": self.write("README.md", README.replace("robotiq/robotiq-sdk", "robotiq/other")),
                "another marketplace": self.write("README.md", README.replace("@robotiq-plugins-openai", "@other")),
                "no plugin command": self.write("README.md", README.replace("codex plugin add ", "codex add ")),
                "no upgrade command": self.write(
                    "README.md", README.replace("codex plugin marketplace upgrade ", "codex plugin marketplace update ")
                ),
                "no remove command": self.write("README.md", README.replace("codex plugin remove ", "codex remove ")),
                "no marketplace remove command": self.write(
                    "README.md", README.replace("codex plugin marketplace remove ", "codex marketplace remove ")
                ),
                "a plugin renamed in the manifest": self.rename("robotiq-gripper"),
            },
        )

    def test_the_setup_skill_carries_its_name(self) -> None:
        self.expect(
            "skill",
            {
                "no front matter": self.write("skills/gripper-setup/SKILL.md", SKILL_BODY),
                "another name": self.write("skills/gripper-setup/SKILL.md", SKILL.replace("gripper-setup", "other")),
                "a name with a suffix": self.write(
                    "skills/gripper-setup/SKILL.md", SKILL.replace("gripper-setup", "gripper-setup-2")
                ),
                "no description": self.write(
                    "skills/gripper-setup/SKILL.md",
                    SKILL.replace("description: Set up the Robotiq gripper tools.\n", ""),
                ),
                "a description of spaces": self.write(
                    "skills/gripper-setup/SKILL.md", SKILL.replace("Set up the Robotiq gripper tools.", "   ")
                ),
                "a description over the limit": self.write(
                    "skills/gripper-setup/SKILL.md", SKILL.replace("Set up the Robotiq gripper tools.", "a" * 1025)
                ),
                "a header that is never closed": self.write(
                    "skills/gripper-setup/SKILL.md", SKILL.replace("\n---\n", "\n")
                ),
            },
        )

    def test_a_header_that_opens_on_a_later_line_is_refused_like_a_missing_one(self) -> None:
        self.assertEqual(check.check_skill_header("x\n" + SKILL), check.check_skill_header(SKILL_BODY))

    def test_the_privacy_policy_must_exist(self) -> None:
        self.expect("files", {"no privacy policy": lambda: (self.root / "openai-plugin" / "PRIVACY.md").unlink()})

    def test_the_readme_names_the_launchers_pin_and_no_other_version(self) -> None:
        self.expect(
            "readme",
            {
                "no pin": self.write("README.md", README.replace("robotiq-mcp==3.2.0", "robotiq-mcp")),
                "another pin": self.write("README.md", README.replace("3.2.0", "3.1.0")),
                "two pins": self.write("README.md", README + "robotiq-mcp==3.1.0\n"),
            },
        )

    def test_the_readme_gives_the_command_of_the_launcher(self) -> None:
        self.expect(
            "readme",
            {
                "no command": self.write("README.md", README.replace(check.program.launcher_command(), "")),
                "a command without an option": self.write("README.md", README.replace(" --frozen", "")),
            },
        )

    def test_the_readme_and_the_skill_name_the_uv_floor_and_no_other_version(self) -> None:
        self.build()
        self.write("README.md", README.replace(check.program.UV_FLOOR, "0.6.0"))()
        self.write("skills/gripper-setup/SKILL.md", SKILL.replace(check.program.UV_FLOOR, "0.6.0"))()
        findings = check.check_repository(self.root, self.files())
        self.assertEqual({finding.rule for finding in findings}, {"uv-version"})
        self.assertEqual(len(findings), 2)

    def test_the_skill_may_name_no_pin_but_not_another_version(self) -> None:
        self.expect(
            "skill",
            {"another pin": self.write("skills/gripper-setup/SKILL.md", SKILL + "robotiq-mcp==3.1.0\n")},
        )
        self.build()
        self.write("skills/gripper-setup/SKILL.md", SKILL + "robotiq-mcp==3.2.0\n")()
        self.assertEqual(self.rules(), set())

    def test_the_readme_quotes_the_safety_notice_of_the_program_it_pins(self) -> None:
        self.build()
        self.write("VERSION", "3.2.0\n", under="root")()
        self.write("grippers/mcp/robotiq_mcp/backend.py", BACKEND, under="root")()
        self.assertEqual(self.rules(), {"notice"})
        self.write("README.md", README + NOTICE + "\n")()
        self.assertEqual(self.rules(), set())

    def test_the_readme_and_the_privacy_policy_name_every_host_the_plugin_reaches(self) -> None:
        for host in HOSTS:
            with self.subTest(host):
                if host != "astral.sh":
                    self.build()
                    self.write("README.md", README.replace(HOSTS_TEXT, HOSTS_TEXT.replace(host, "example.com")))()
                    self.assertEqual(self.rules(), {"hosts"})
                self.build()
                self.write("openai-plugin/PRIVACY.md", HOSTS_TEXT.replace(host, "example.com"), under="root")()
                self.assertEqual(self.rules(), {"hosts"})

    def test_a_skill_description_may_sit_exactly_on_the_limit(self) -> None:
        self.build()
        self.write("skills/gripper-setup/SKILL.md", SKILL.replace("Set up the Robotiq gripper tools.", "a" * 1024))()
        self.assertEqual(self.rules(), set())

    def test_the_readme_and_the_skill_name_every_tool_and_both_installers(self) -> None:
        for item in (*TOOLS, *INSTALLERS):
            with self.subTest(item):
                self.build()
                self.write("README.md", README.replace(item, "x"))()
                self.assertEqual(self.rules(), {"readme"})
                self.build()
                self.write("skills/gripper-setup/SKILL.md", SKILL.replace(item, "x"))()
                self.assertEqual(self.rules(), {"skill"})

    def test_a_host_is_not_met_by_a_longer_name_that_holds_it(self) -> None:
        for host, longer in (
            ("astral.sh", "example.com"),
            ("github.com", "evil-github.com"),
            ("github.com", "github.company"),
        ):
            with self.subTest(longer):
                self.build()
                self.write("openai-plugin/PRIVACY.md", HOSTS_TEXT.replace(f", {host},", f", {longer},"), under="root")()
                self.assertEqual(self.rules(), {"hosts"})

    def test_the_author_the_repository_and_the_license_are_text_and_the_author_has_only_known_keys(self) -> None:
        self.expect(
            "manifest",
            {
                "an author key that is not known": self.set_manifest(lambda d: d["author"].update(phone="1")),
                "an author email that is not text": self.set_manifest(lambda d: d["author"].update(email=5)),
                "an author url that is not text": self.set_manifest(lambda d: d["author"].update(url=5)),
                "an author that is text": self.set_manifest(lambda d: d.update(author="Robotiq")),
                "a repository that is not text": self.set_manifest(lambda d: d.update(repository=5)),
                "a license that is not text": self.set_manifest(lambda d: d.update(license=5)),
                "an author name over the limit": self.set_manifest(lambda d: d.update(author={"name": "a" * 121})),
                "an empty author name": self.set_manifest(lambda d: d.update(author={"name": ""})),
            },
        )
        self.build()
        self.set_manifest(
            lambda d: d.update(author={"name": "a" * 120, "email": "a@b.c", "url": "https://example.com"})
        )()
        self.assertEqual(self.rules(), set())

    def test_the_marketplace_name_uses_only_letters_digits_underscores_and_hyphens(self) -> None:
        def rename(name: str) -> Callable[[], None]:
            def apply() -> None:
                self.set_marketplace(lambda d: d.update(name=name))()
                self.write("README.md", README.replace("robotiq-plugins-openai", name))()

            return apply

        self.expect(
            "names",
            {
                "a dot": rename("robotiq.plugins"),
                "a space": rename("Robotiq Plugins"),
                "an at sign": rename("robotiq@plugins"),
                "an empty name": rename(""),
                "a name that is not text": self.set_marketplace(lambda d: d.update(name=5)),
            },
        )
        self.build()
        rename("Robotiq_Plugins-2")()
        self.assertEqual(self.rules(), set())

    def test_the_marketplace_interface_is_a_display_name(self) -> None:
        self.expect(
            "names",
            {
                "text": self.set_marketplace(lambda d: d.update(interface="x")),
                "a display name that is not text": self.set_marketplace(lambda d: d["interface"].update(displayName=5)),
            },
        )
        self.build()
        self.set_marketplace(lambda d: d["interface"].pop("displayName"))()
        self.assertEqual(self.rules(), set())
        self.build()
        self.set_marketplace(lambda d: d.pop("interface"))()
        self.assertEqual(self.rules(), set())

    def test_the_listing_text_holds_no_control_or_invisible_character(self) -> None:
        self.expect(
            "interface",
            {
                "a trailing line break": self.set_interface(displayName="Robotiq Gripper\n"),
                "a null character": self.set_interface(displayName="Robotiq\x00Gripper"),
                "a tab": self.set_interface(displayName="Robotiq\tGripper"),
                "a zero width space": self.set_interface(displayName="Robotiq\u200bGripper"),
                "a line separator": self.set_interface(shortDescription="a\u2028b"),
                "a paragraph separator": self.set_interface(shortDescription="a\u2029b"),
                "a developer name on two lines": self.set_interface(developerName="Robotiq\nInc"),
                "a capability with a tab": self.set_interface(capabilities=["a\tb"]),
                "a prompt with a zero width space": self.set_interface(defaultPrompt=["Open\u200b it"]),
                "a long description with a carriage return": self.set_interface(longDescription="a\rb"),
            },
        )
        self.build()
        self.set_interface(longDescription="one\ntwo")()
        self.assertEqual(self.rules(), set())

    def test_the_limits_of_the_lists_and_of_the_icon_sizes_include_the_limit(self) -> None:
        self.build()
        self.set_interface(
            capabilities=["a" * 120] * 20, defaultPrompt=["a" * 127 + "b", "a" * 127 + "c", "a" * 127 + "d"]
        )()
        self.set_manifest(lambda d: d.update(version="1.0.0"))()
        self.assertEqual(self.rules(), set())
        for good in ("a" * 64, "robotiq2-connector"):
            with self.subTest(good):
                self.build()
                self.rename(good)()
                self.assertEqual(self.rules() - {"readme"}, set())
        for size in (48, 4096):
            with self.subTest(size):
                self.build()
                self.write("assets/robotiq-logo.png", png(size, size))()
                self.write("assets/robotiq-logo.png", png(size, size), under="claude")()
                self.assertEqual(self.rules(), set())

    def test_a_logo_that_is_not_a_whole_png_is_refused_without_a_crash(self) -> None:
        for label, data in {
            "tall": png(256, 512),
            "cut short": b"\x89PNG\r\n\x1a\n" + b"\x00" * 4,
            "square but not a png": b"x" * 16 + struct.pack(">II", 512, 512) + b"x" * 8,
        }.items():
            with self.subTest(label):
                self.build()
                self.write("assets/robotiq-logo.png", data)()
                self.write("assets/robotiq-logo.png", data, under="claude")()
                self.assertEqual(self.rules(), {"icon"})
        self.build()
        self.set_interface(logo="./assets")()
        self.assertEqual(self.rules(), {"icon"})

    def test_a_logo_path_has_no_parent_segment(self) -> None:
        self.expect(
            "icon",
            {
                "a parent segment inside the plugin": self.set_interface(logo="./assets/../assets/robotiq-logo.png"),
                "a path out of the plugin to a png": lambda: (
                    self.write("../outside.png", LOGO)(),
                    self.set_interface(logo="./../outside.png")(),
                )[1],
            },
        )

    def test_the_command_line_exits_with_the_status_of_the_findings(self) -> None:
        self.build()
        for folder in ("openai-plugin", "claude-plugin"):
            (self.root / folder / "scripts").mkdir()
            shutil.copy(REPOSITORY / folder / "scripts" / "check.py", self.root / folder / "scripts" / "check.py")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True, capture_output=True)
        script = self.root / "openai-plugin" / "scripts" / "check.py"
        clean = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
        self.assertEqual((clean.returncode, clean.stdout), (0, ""))
        (self.plugin / "notes.txt").write_text("x")
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True, capture_output=True)
        broken = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
        self.assertEqual(broken.returncode, 1)
        self.assertIn("files: notes.txt", broken.stdout)
        unknown = subprocess.run([sys.executable, str(script), "--bogus"], capture_output=True, text=True)
        self.assertEqual(unknown.returncode, 2)

    def test_a_missing_or_malformed_file_is_reported_as_a_structure_problem(self) -> None:
        self.expect(
            "structure",
            {
                "no manifest": lambda: self.manifest.unlink(),
                "no servers file": lambda: self.servers.unlink(),
                "no marketplace": lambda: self.marketplace.unlink(),
                "no project file": lambda: (self.plugin / "pyproject.toml").unlink(),
                "a manifest that is not JSON": self.write("plugin.json", "{"),
                "a manifest that is a list": lambda: write_json(self.manifest, []),
                "a servers file that is a list": lambda: write_json(self.servers, []),
                "servers that are a list": lambda: write_json(self.servers, {"mcpServers": ["gripper"]}),
                "a server that is a list": lambda: write_json(self.servers, {"mcpServers": {"gripper": []}}),
                "an interface that is a string": self.set_manifest(
                    lambda d: d["extensions"]["com.openai"].update(interface="x")
                ),
                "a marketplace that is a list": lambda: write_json(self.marketplace, []),
                "plugins that are strings": self.set_marketplace(lambda d: d.update(plugins=["a"])),
                "plugins that are an object": self.set_marketplace(lambda d: d.update(plugins={"a": 1})),
                "an interface that is null": self.set_manifest(
                    lambda d: d["extensions"]["com.openai"].update(interface=None)
                ),
                "a logo path with a null character": self.set_interface(logo="./assets/\x00.png"),
                "a project file that holds a string": self.write("pyproject.toml", 'project = "x"\n'),
            },
        )

    def test_a_directory_that_is_not_a_repository_is_reported_with_git_s_own_words(self) -> None:
        self.build()
        messages = [finding.message for finding in check.check_repository(self.root)]
        self.assertEqual(len(messages), 1)
        self.assertIn("git", messages[0].lower())

    def test_a_file_git_has_not_been_told_about_counts(self) -> None:
        self.build()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True, capture_output=True)
        self.write("notes.txt", "x")()
        self.assertEqual({finding.rule for finding in check.check_repository(self.root)}, {"files"})


if __name__ == "__main__":
    unittest.main()
