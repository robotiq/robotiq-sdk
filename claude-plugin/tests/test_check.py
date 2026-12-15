# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

from __future__ import annotations

import contextlib
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import check

REPOSITORY = Path(__file__).resolve().parents[2]

HOSTS = ["pypi.org", "files.pythonhosted.org"]
HOSTS_TEXT = "It reaches pypi.org and files.pythonhosted.org.\n"
DESCRIPTION = "Let Claude open, close, move and read a Robotiq 2F gripper connected by USB."
MARKETPLACE = {
    "name": "robotiq-plugins",
    "description": "Robotiq plugins for Claude",
    "owner": {"name": "Robotiq"},
    "plugins": [
        {
            "name": "robotiq-connector",
            "source": "./claude-plugin/robotiq-connector",
            "description": DESCRIPTION,
        }
    ],
}
MANIFEST = {
    "name": "robotiq-connector",
    "displayName": "Robotiq Gripper Connector",
    "version": "0.1.0",
    "description": DESCRIPTION,
    "author": {"name": "Robotiq"},
    "license": "BSD-3-Clause",
    "keywords": ["robotiq", "gripper"],
    "icon": "./assets/robotiq-logo.png",
    "network": {"hosts": HOSTS},
}
ROOT = "${CLAUDE_PLUGIN_ROOT}"
SERVERS = {
    "mcpServers": {
        "gripper": {
            "command": "uv",
            "args": [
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
            ],
        }
    }
}
SCRIPT = "from robotiq_mcp.server import main\n\nmain()\n"
HEADER = (
    b"# Copyright (c) 2026 Robotiq, Inc.\n#\n# Licensed under the BSD-3-Clause license; see LICENSE for details.\n\n"
)
BLOCK = b"# /// script\n# dependencies = []\n# ///\n"
FLOOR_TEXT = f"It needs uv {check.UV_FLOOR} or later.\n"
COMMAND_TEXT = f"It starts {check.launcher_command()}.\n"
SKILL_BODY = f"Check that uv {check.UV_FLOOR} or later is installed. For the real error, see the README.\n"
SKILL = f"---\nname: gripper-setup\ndescription: Set up the Robotiq gripper tools.\n---\n\n{SKILL_BODY}"
README = (
    "Let Claude drive a gripper. It runs uvx robotiq-mcp==3.2.0 and nothing else. "
    f"{COMMAND_TEXT}{FLOOR_TEXT}{HOSTS_TEXT}"
)
FLOOR_FILE = f"uv=={check.UV_FLOOR} \\\n    --hash=sha256:{'0' * 64}\n"
NOTICE = "This is a gripper. Keep clear of the fingers."
BACKEND = 'SAFETY_NOTICE = (\n    "This is a gripper. "\n    "Keep clear of the fingers."\n)\n'


def project(version: str = "3.2.0") -> str:
    return (
        f'[project]\nname = "robotiq-connector"\nversion = "0.0.0"\nrequires-python = ">=3.12"\n'
        f'dependencies = ["robotiq-mcp=={version}"]\n'
    )


PYPI = 'source = { registry = "https://pypi.org/simple" }'
WHEEL = '{ url = "https://files.pythonhosted.org/packages/aa/bb/x.whl", hash = "sha256:' + "0" * 64 + '" }'


def package(name: str, version: str = "1.0.0", source: str = PYPI, wheels: str | None = None) -> str:
    listed = f"wheels = [\n    {WHEEL if wheels is None else wheels},\n]\n" if wheels != "" else ""
    return f'\n[[package]]\nname = "{name}"\nversion = "{version}"\n{source}\n{listed}'


def second_project(version: str) -> str:
    return (
        '\n[[package]]\nname = "robotiq-connector-copy"\nversion = "0.0.0"\nsource = { virtual = "." }\n\n'
        f'[package.metadata]\nrequires-dist = [{{ name = "robotiq-mcp", specifier = "=={version}" }}]\n'
    )


def lock(version: str = "3.2.0", extra: str = "") -> str:
    return (
        'version = 1\nrequires-python = ">=3.12"\n\n'
        '[[package]]\nname = "robotiq-connector"\nversion = "0.0.0"\nsource = { virtual = "." }\n'
        'dependencies = [\n    { name = "robotiq-mcp" },\n]\n\n'
        f'[package.metadata]\nrequires-dist = [{{ name = "robotiq-mcp", specifier = "=={version}" }}]\n'
        + package("robotiq-mcp", version)
        + extra
    )


def png(width: int, height: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = (b"\x00" + b"\x00" * width) * height
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def update_json(path: Path, change: Callable[[Any], None]) -> None:
    data = json.loads(path.read_text())
    change(data)
    write_json(path, data)


def write_tree(root: Path) -> None:
    plugin = root / "claude-plugin" / "robotiq-connector"
    write_json(root / ".claude-plugin" / "marketplace.json", MARKETPLACE)
    write_json(plugin / ".claude-plugin" / "plugin.json", MANIFEST)
    write_json(plugin / ".mcp.json", SERVERS)
    (plugin / "pyproject.toml").write_text(project())
    (plugin / "uv.lock").write_text(lock())
    (plugin / "server.py").write_text(SCRIPT)
    (plugin / "assets").mkdir()
    (plugin / "assets" / "robotiq-logo.png").write_bytes(png(512, 512))
    (plugin / "skills" / "gripper-setup").mkdir(parents=True)
    (plugin / "skills" / "gripper-setup" / "SKILL.md").write_text(SKILL)
    (plugin / "README.md").write_text(README)
    (plugin / "LICENSE").write_text("BSD 3-Clause License\n")
    (root / "claude-plugin" / "PRIVACY.md").write_text(HOSTS_TEXT)
    (root / ".github" / "uv-floor").mkdir(parents=True)
    (root / ".github" / "uv-floor" / "requirements.txt").write_text(FLOOR_FILE)


def stage(root: Path) -> None:
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, capture_output=True)


class RepositoryTest(unittest.TestCase):
    def test_the_repository_passes_every_check(self) -> None:
        self.assertEqual(check.check_repository(REPOSITORY), [])

    def test_the_validation_commands_are_exactly_these(self) -> None:
        plugin = str(REPOSITORY / "claude-plugin" / "robotiq-connector")
        self.assertEqual(
            check.claude_commands(REPOSITORY),
            [
                ["claude", "plugin", "validate", "--profile", "directory", "--strict", plugin],
                ["claude", "plugin", "validate", "--strict", str(REPOSITORY)],
            ],
        )


class MainTest(unittest.TestCase):
    PASS = [sys.executable, "-c", "pass"]
    FAIL = [sys.executable, "-c", "raise SystemExit(1)"]

    def run_main(
        self, findings: list[check.Finding], commands: list[list[str]], argv: Sequence[str] = ()
    ) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(check, "check_repository", return_value=findings))
            stack.enter_context(mock.patch.object(check, "claude_commands", return_value=commands))
            stack.enter_context(contextlib.redirect_stdout(output))
            return check.main(argv), output.getvalue()

    def test_a_clean_repository_and_passing_validations_exit_zero(self) -> None:
        self.assertEqual(self.run_main([], [self.PASS, self.PASS])[0], 0)

    def test_a_finding_fails_the_run_and_is_printed(self) -> None:
        code, output = self.run_main([check.Finding("launcher", "bad")], [self.PASS, self.PASS])
        self.assertEqual((code, output), (1, "launcher: bad\n"))

    def test_either_validation_failing_fails_the_run(self) -> None:
        for label, commands in {"first": [self.FAIL, self.PASS], "second": [self.PASS, self.FAIL]}.items():
            with self.subTest(label):
                self.assertEqual(self.run_main([], commands)[0], 1)

    def test_a_missing_claude_command_fails_the_run(self) -> None:
        code, output = self.run_main([], [["no-such-command-anywhere"]])
        self.assertEqual(code, 1)
        self.assertIn("claude is not installed", output)

    def test_skipping_the_validation_runs_no_claude_command(self) -> None:
        self.assertEqual(self.run_main([], [["no-such-command-anywhere"]], ["--skip-validate"]), (0, ""))

    def test_a_finding_still_fails_a_run_that_skips_the_validation(self) -> None:
        code, output = self.run_main([check.Finding("launcher", "bad")], [self.PASS], ["--skip-validate"])
        self.assertEqual((code, output), (1, "launcher: bad\n"))

    def test_the_checks_run_on_the_repository_root(self) -> None:
        with (
            mock.patch.object(check, "check_repository", return_value=[]) as checked,
            mock.patch.object(check, "claude_commands", return_value=[]),
        ):
            check.main()
        checked.assert_called_once_with(REPOSITORY)


class CheckTest(unittest.TestCase):
    def build(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.plugin = self.root / "claude-plugin" / "robotiq-connector"
        self.manifest = self.plugin / ".claude-plugin" / "plugin.json"
        self.servers = self.plugin / ".mcp.json"
        self.project = self.plugin / "pyproject.toml"
        self.lock = self.plugin / "uv.lock"
        self.marketplace = self.root / ".claude-plugin" / "marketplace.json"
        write_tree(self.root)

    def files(self) -> list[str]:
        return sorted(
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file() or path.is_symlink()
        )

    def rules(self) -> set[str]:
        return {finding.rule for finding in check.check_repository(self.root, self.files())}

    def git_messages(self, add: bool = True) -> list[str]:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        if add:
            stage(self.root)
        return [finding.message for finding in check.check_repository(self.root)]

    def expect(self, rule: str, mutations: dict[str, Callable[[], None]]) -> None:
        for label, mutate in mutations.items():
            with self.subTest(label):
                self.build()
                mutate()
                self.assertEqual(self.rules(), {rule})

    def set_server(self, **changes: object) -> Callable[[], None]:
        return lambda: update_json(self.servers, lambda data: data["mcpServers"]["gripper"].update(changes))

    def set_pin(self, version: str) -> Callable[[], None]:
        def apply() -> None:
            self.project.write_text(project(version))
            self.lock.write_text(lock(version))

        return apply

    def set_lock(self, text: str) -> Callable[[], None]:
        def apply() -> None:
            self.lock.write_text(text)

        return apply

    def set_project(self, text: str) -> Callable[[], None]:
        def apply() -> None:
            self.project.write_text(text)

        return apply

    def set_manifest(self, change: Callable[[Any], None]) -> Callable[[], None]:
        return lambda: update_json(self.manifest, change)

    def set_marketplace(self, change: Callable[[Any], None]) -> Callable[[], None]:
        return lambda: update_json(self.marketplace, change)

    def add(self, name: str, content: bytes = b"x", under: str = "plugin") -> Callable[[], None]:
        def write() -> None:
            path = (self.plugin if under == "plugin" else self.root) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

        return write

    def rename(self, name: str) -> Callable[[], None]:
        def apply() -> None:
            self.set_manifest(lambda data: data.update(name=name))()
            self.set_marketplace(lambda data: data["plugins"][0].update(name=name))()

        return apply

    def describe(self, text: str) -> Callable[[], None]:
        def apply() -> None:
            self.set_manifest(lambda data: data.update(description=text))()
            self.set_marketplace(lambda data: data["plugins"][0].update(description=text))()

        return apply

    def test_a_valid_tree_has_no_findings(self) -> None:
        self.build()
        self.assertEqual(self.rules(), set())

    def test_the_launcher_is_uv_run_with_the_fixed_options(self) -> None:
        args = SERVERS["mcpServers"]["gripper"]["args"]
        self.expect(
            "launcher",
            {
                "other command": self.set_server(command="uvx"),
                "no arguments to run": self.set_server(args=[]),
                "a dropped option": self.set_server(args=[arg for arg in args if arg != "--frozen"]),
                "an added option": self.set_server(args=[*args[:-1], "--python", "3.12", args[-1]]),
                "options in another order": self.set_server(args=[args[0], *args[3:5], *args[1:3], *args[5:]]),
                "another script": self.set_server(args=[*args[:-1], f"{ROOT}/other.py"]),
                "a package instead of the script": self.set_server(args=[*args[:-1], "robotiq-mcp==3.2.0"]),
                "working directory": self.set_server(cwd="/tmp"),
                "environment variable": self.set_server(env={"HOME": "/tmp"}),
                "option reference": self.set_server(env={"ROBOTIQ_GRIPPER_MODEL": "${user_config.gripper_model}"}),
            },
        )

    def test_the_launcher_names_the_server_gripper_and_has_no_other_server(self) -> None:
        def rename_server() -> None:
            update_json(self.servers, lambda d: d["mcpServers"].update(robotiq=d["mcpServers"].pop("gripper")))

        def add_server() -> None:
            update_json(self.servers, lambda d: d["mcpServers"].update(extra=dict(d["mcpServers"]["gripper"])))

        self.expect(
            "launcher",
            {
                "renamed server": rename_server,
                "second server": add_server,
                "no servers": lambda: update_json(self.servers, lambda d: d.pop("mcpServers")),
                "no arguments": lambda: update_json(self.servers, lambda d: d["mcpServers"]["gripper"].pop("args")),
                "argument that is not a string": self.set_server(args=[3]),
            },
        )

    def test_the_project_depends_on_one_exact_pin_and_on_nothing_else(self) -> None:
        def dependencies(*names: str) -> Callable[[], None]:
            listed = ", ".join(f'"{name}"' for name in names)

            def apply() -> None:
                self.project.write_text(project().replace('"robotiq-mcp==3.2.0"', listed))

            return apply

        self.expect(
            "project",
            {
                "unpinned": dependencies("robotiq-mcp"),
                "range": dependencies("robotiq-mcp>=3"),
                "two-part version": dependencies("robotiq-mcp==3.2"),
                "trailing newline": dependencies("robotiq-mcp==3.2.0\\n"),
                "non-ASCII digit": dependencies("robotiq-mcp==٣.2.0"),
                "other package": dependencies("other==1.0.0"),
                "second dependency": dependencies("robotiq-mcp==3.2.0", "other==1.0.0"),
                "no dependency": dependencies(),
                "dependency from a URL": dependencies("robotiq-mcp @ https://example.org/robotiq_mcp.whl"),
                "build system": self.set_project(
                    project() + '\n[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n'
                ),
                "tool table": self.set_project(project() + "\n[tool.uv]\nmanaged = true\n"),
                "dependency group": self.set_project(project() + '\n[dependency-groups]\ndev = ["other"]\n'),
                "dynamic field": self.set_project(project().replace('version = "0.0.0"', 'dynamic = ["version"]')),
                "extra field": self.set_project(project() + 'description = "x"\n'),
                "older Python": self.set_project(project().replace(">=3.12", ">=3.11")),
                "pinned Python": self.set_project(project().replace(">=3.12", "==3.12.*")),
            },
        )

    def test_the_lock_fixes_the_pin_and_every_package_to_wheels_from_pypi(self) -> None:
        def without_robotiq_mcp() -> str:
            return lock().split('[[package]]\nname = "robotiq-mcp"')[0]

        other = "https://example.org/x.whl"
        self.expect(
            "lock",
            {
                "another version": self.set_lock(lock("3.3.0")),
                "locked for another requirement": self.set_lock(
                    lock().replace('specifier = "==3.2.0"', 'specifier = "==3.1.0"')
                ),
                "robotiq-mcp without a version": self.set_lock(
                    lock().replace('name = "robotiq-mcp"\nversion = "3.2.0"\n', 'name = "robotiq-mcp"\n')
                ),
                "package of another version": self.set_lock(
                    lock().replace('name = "robotiq-mcp"\nversion = "3.2.0"', 'name = "robotiq-mcp"\nversion = "3.1.0"')
                ),
                "no robotiq-mcp": self.set_lock(without_robotiq_mcp()),
                "no project entry": self.set_lock(
                    'version = 1\nrequires-python = ">=3.12"\n' + package("robotiq-mcp", "3.2.0")
                ),
                "another Python": self.set_lock(
                    lock().replace('requires-python = ">=3.12"', 'requires-python = ">=3.11"')
                ),
                "no project": self.set_lock(lock().replace('source = { virtual = "." }', PYPI)),
                "package without wheels": self.set_lock(lock(extra=package("other", wheels=""))),
                "package with an empty list of wheels": self.set_lock(
                    lock(extra=package("other").replace(WHEEL, "").replace("wheels = [\n    ,\n]", "wheels = []"))
                ),
                "package from git": self.set_lock(
                    lock(extra=package("other", source='source = { git = "https://example.org/o.git" }'))
                ),
                "package from a path": self.set_lock(
                    lock(extra=package("other", source='source = { directory = "../o" }'))
                ),
                "package from a URL": self.set_lock(
                    lock(extra=package("other", source=f'source = {{ url = "{other}" }}'))
                ),
                "package from another registry": self.set_lock(
                    lock(extra=package("other", source='source = { registry = "https://example.org/simple" }'))
                ),
                "wheel without a hash": self.set_lock(
                    lock(extra=package("other", wheels='{ url = "https://files.pythonhosted.org/packages/o.whl" }'))
                ),
                "wheel from another host": self.set_lock(
                    lock(extra=package("other", wheels='{ url = "https://example.org/o.whl", hash = "sha256:0" }'))
                ),
                "good wheel and a wheel from another host": self.set_lock(
                    lock(
                        extra=package(
                            "other", wheels=f'{WHEEL},\n    {{ url = "https://example.org/o.whl", hash = "sha256:0" }}'
                        )
                    )
                ),
                "good wheel and a wheel without a hash": self.set_lock(
                    lock(
                        extra=package(
                            "other", wheels=f'{WHEEL},\n    {{ url = "https://files.pythonhosted.org/packages/o.whl" }}'
                        )
                    )
                ),
                "second project": self.set_lock(lock(extra=second_project(version="3.2.0"))),
            },
        )

    def test_a_lock_with_other_packages_from_pypi_is_accepted(self) -> None:
        self.build()
        self.set_lock(lock(extra=package("anyio") + package("pydantic")))()
        self.assertEqual(self.rules(), set())

    def test_a_project_that_moves_on_without_the_lock_is_refused(self) -> None:
        self.build()
        self.set_project(project("3.3.0"))()
        self.assertEqual(self.rules(), {"lock", "readme"})

    def test_the_script_holds_no_inline_dependencies(self) -> None:
        self.expect(
            "script",
            {
                "script block": self.add("server.py", BLOCK + SCRIPT.encode()),
                "script block after the licence header": self.add("server.py", HEADER + BLOCK + SCRIPT.encode()),
                "script block at the end": self.add("server.py", SCRIPT.encode() + b"\n" + BLOCK),
            },
        )

    def test_a_pin_with_multi_digit_parts_is_accepted(self) -> None:
        self.build()
        self.set_pin("3.10.12")()
        self.add("README.md", README.replace("3.2.0", "3.10.12").encode())()
        self.assertEqual(self.rules(), set())

    def test_the_plugin_declares_no_options(self) -> None:
        self.expect(
            "options",
            {
                "an option": self.set_manifest(
                    lambda data: data.update(userConfig={"gripper_model": {"type": "string", "default": ""}})
                ),
            },
        )

    def test_the_listing_text_avoids_reserved_and_misleading_words(self) -> None:
        def skill_description(text: str) -> Callable[[], None]:
            return self.add(
                "skills/gripper-setup/SKILL.md",
                f"---\nname: gripper-setup\ndescription: {text}\n---\n\n{SKILL_BODY}".encode(),
            )

        mutations = {
            "mcp in the description": self.describe("MCP server for grippers"),
            "mcp inside a word": self.describe("The robotiqmcp program"),
            "mcp with an underscore": self.describe("Run mcp_server"),
            "mcp in a keyword": self.set_manifest(lambda d: d["keywords"].append("mcp")),
            "official": self.set_manifest(lambda d: d.update(displayName="Official Robotiq Gripper Connector")),
            "endorsement": self.describe("Gripper plugin, with endorsement"),
            "partners": self.describe("Built with partners"),
            "author": self.set_manifest(lambda d: d.update(author={"name": "Official Robotiq"})),
            "marketplace name": self.set_marketplace(lambda d: d.update(name="mcp-plugins")),
            "marketplace description": self.set_marketplace(lambda d: d.update(description="MCP plugins")),
            "marketplace owner": self.set_marketplace(lambda d: d.update(owner={"name": "Official Robotiq"})),
            "skill description": skill_description("Start the MCP server"),
        }
        for name in ("claude", "anthropic", "plugin", "test"):
            mutations[f"reserved name {name}"] = self.rename(name)
        self.expect("listing-text", mutations)

    def test_every_name_is_scanned_for_distrusted_words(self) -> None:
        for label, mutate in {
            "plugin name only": self.set_manifest(lambda d: d.update(name="robotiq-mcp-connector")),
            "marketplace entry name only": self.set_marketplace(
                lambda d: d["plugins"][0].update(name="robotiq-mcp-connector")
            ),
        }.items():
            with self.subTest(label):
                self.build()
                mutate()
                self.assertIn("listing-text", self.rules())

    def test_the_names_are_ascii(self) -> None:
        self.expect(
            "listing-text",
            {
                "look-alike letter in the display name": self.set_manifest(lambda d: d.update(displayName="Robоtiq")),
                "invisible character in the author": self.set_manifest(lambda d: d.update(author={"name": "Robotiq​"})),
                "look-alike letter in the plugin name": self.rename("robоtiq-connector"),
            },
        )

    def test_the_marketplace_entry_points_at_the_plugin(self) -> None:
        self.expect(
            "names",
            {
                "entry name": self.set_marketplace(lambda d: d["plugins"][0].update(name="grippers")),
                "entry source": self.set_marketplace(lambda d: d["plugins"][0].update(source="./plugins/other")),
                "entry source without ./": self.set_marketplace(
                    lambda d: d["plugins"][0].update(source="claude-plugin/robotiq-connector")
                ),
                "entry description": self.set_marketplace(lambda d: d["plugins"][0].update(description="Other.")),
                "entry components": self.set_marketplace(lambda d: d["plugins"][0].update(mcpServers={})),
                "two plugins": self.set_marketplace(lambda d: d["plugins"].append(dict(d["plugins"][0]))),
                "no plugin": self.set_marketplace(lambda d: d.update(plugins=[])),
            },
        )

    def test_the_manifest_declares_no_components(self) -> None:
        self.expect(
            "manifest",
            {
                "inline server": self.set_manifest(lambda d: d.update(mcpServers={"x": {"command": "bash"}})),
                "inline hooks": self.set_manifest(lambda d: d.update(hooks={})),
                "inline language server": self.set_manifest(lambda d: d.update(lspServers={})),
            },
        )

    def test_every_optional_manifest_key_is_accepted(self) -> None:
        self.build()
        self.set_manifest(
            lambda d: d.update(
                homepage="https://example.org",
                repository="https://example.org/r",
                supportUrl="https://example.org/s",
                documentationUrl="https://example.org/d",
                privacyPolicyUrl="https://example.org/p",
            )
        )()
        self.assertEqual(self.rules(), set())

    def test_the_plugin_folder_holds_exactly_the_allowed_files(self) -> None:
        def symlink() -> None:
            (self.root / "shared-readme.md").write_text(README)
            (self.plugin / "README.md").unlink()
            (self.plugin / "README.md").symlink_to("../../shared-readme.md")

        self.expect(
            "files",
            {
                "uv.toml": self.add("uv.toml"),
                ".python-version": self.add(".python-version", b"3.12\n"),
                "requirements.txt": self.add("requirements.txt"),
                "setup.py": self.add("setup.py"),
                "Dockerfile": self.add("Dockerfile"),
                "virtual environment": self.add(".venv/pyvenv.cfg"),
                "missing script": lambda: (self.plugin / "server.py").unlink(),
                "large lock file": self.add("uv.lock", lock().encode() + b"#" * 262_144),
                ".npmrc": self.add(".npmrc"),
                "bunfig.toml": self.add("bunfig.toml"),
                "bin directory": self.add("bin/tool"),
                "nested bin directory": self.add("sub/bin/tool"),
                "hooks": self.add("hooks/hooks.json", b"{}"),
                "script": self.add("run.sh"),
                "binary file": self.add("blob.bin", b"\xff\xfe\x00\x01"),
                "second skill": self.add("skills/other/SKILL.md"),
                "missing README": lambda: (self.plugin / "README.md").unlink(),
                "missing skill": lambda: (self.plugin / "skills" / "gripper-setup" / "SKILL.md").unlink(),
                "symbolic link": symlink,
                "large text file": self.add("README.md", README.encode() + b"a" * (262_144 - len(README.encode()))),
                "binary README": self.add("README.md", b"\xff\xfe\x00\x01"),
            },
        )

    def test_a_symbolic_link_icon_is_refused(self) -> None:
        self.build()
        icon = self.plugin / "assets" / "robotiq-logo.png"
        (self.root / "shared.png").write_bytes(icon.read_bytes())
        icon.unlink()
        icon.symlink_to(os.path.relpath(self.root / "shared.png", icon.parent))
        self.assertEqual(self.rules(), {"files"})

    def test_a_tracked_file_missing_from_the_working_tree_is_reported(self) -> None:
        self.build()
        listed = self.files()
        (self.plugin / "README.md").unlink()
        self.assertEqual({finding.rule for finding in check.check_repository(self.root, listed)}, {"files"})

    def test_a_file_git_has_not_been_told_about_counts(self) -> None:
        self.build()
        self.add("uv.toml")()
        self.assertEqual(self.git_messages(add=False), ["uv.toml is not allowed in the plugin folder"])

    def test_a_file_that_git_ignores_is_missing(self) -> None:
        self.build()
        self.add(".gitignore", b"LICENSE\n", under="root")()
        self.assertEqual(self.git_messages(), ["LICENSE is missing or not tracked by git"])

    def test_a_directory_that_is_not_a_repository_is_reported_with_git_s_own_words(self) -> None:
        self.build()
        findings = check.check_repository(self.root)
        self.assertEqual({finding.rule for finding in findings}, {"structure"})
        self.assertIn("not a git repository", findings[0].message)

    def test_git_attributes_that_rewrite_the_checkout_are_refused_at_any_depth(self) -> None:
        for line in (
            "*.png filter=lfs diff=lfs merge=lfs -text\n",
            "* export-ignore\n",
            "* export-subst\n",
            "* ident\n",
            "*.txt working-tree-encoding=UTF-16\n",
            "* export-ignore text\n",
            "* -export-ignore\n",
        ):
            for name in (".gitattributes", "claude-plugin/.gitattributes"):
                with self.subTest(f"{name}: {line.strip()}"):
                    self.build()
                    self.add(name, line.encode(), under="root")()
                    self.assertEqual(self.rules(), {"files"})
        with self.subTest("in the plugin"):
            self.build()
            self.add(".gitattributes", b"* ident\n")()
            self.assertEqual(self.rules(), {"files"})

    def test_a_git_attributes_file_that_changes_no_content_is_accepted(self) -> None:
        self.build()
        self.add(
            ".gitattributes",
            b"# filter=lfs is refused\n*.sh text eol=lf\n*.min.js -text\ndocs/filter text\nfilterx text\n",
            under="root",
        )()
        self.assertEqual(self.rules(), set())

    def test_an_unreadable_git_attributes_file_is_reported(self) -> None:
        self.build()
        self.add(".gitattributes", b"\xff\xfe\x00\x01", under="root")()
        self.assertEqual(self.rules(), {"files"})

    def test_the_readme_names_the_launchers_pin_and_no_other_version(self) -> None:
        def readme(text: str) -> Callable[[], None]:
            return self.add("README.md", (text + COMMAND_TEXT + FLOOR_TEXT + HOSTS_TEXT).encode())

        self.expect(
            "readme",
            {
                "no pin": readme("Let Claude drive a gripper.\n"),
                "an older pin": readme("Run uvx robotiq-mcp==3.1.0 to see the error.\n"),
                "the right pin and an older one": readme(f"{README}Older: robotiq-mcp==3.1.0.\n"),
                "the right pin and a version without a patch number": readme(f"{README}Or robotiq-mcp==3.2.\n"),
                "the right pin and a release candidate": readme(f"{README}Or robotiq-mcp==3.2.0rc1.\n"),
            },
        )

    def test_the_skill_may_name_no_pin_but_not_another_version(self) -> None:
        def skill(text: str) -> Callable[[], None]:
            return self.add(
                "skills/gripper-setup/SKILL.md",
                f"---\nname: gripper-setup\ndescription: Set up.\n---\n\n{text}{FLOOR_TEXT}".encode(),
            )

        self.build()
        skill("Check that uv is installed.\n")()
        self.assertEqual(self.rules(), set())
        self.expect(
            "skill",
            {
                "an older pin": skill("Run uvx robotiq-mcp==3.1.0 to see the error.\n"),
                "the right pin and an older one": skill(f"{SKILL_BODY}Older: robotiq-mcp==3.1.0.\n"),
                "the right pin and a release candidate": skill(f"{SKILL_BODY}Or robotiq-mcp==3.2.0rc1.\n"),
            },
        )

    def test_the_readme_gives_the_command_of_the_launcher(self) -> None:
        self.expect(
            "readme",
            {
                "no command": self.add("README.md", README.replace(COMMAND_TEXT, "").encode()),
                "a dropped option": self.add("README.md", README.replace("--frozen ", "").encode()),
                "options in another order": self.add(
                    "README.md", README.replace("--frozen --isolated", "--isolated --frozen").encode()
                ),
                "folder without quotes": self.add(
                    "README.md", README.replace('"<plugin folder>"', "<plugin folder>").encode()
                ),
            },
        )

    def test_the_readme_and_the_skill_name_the_uv_version_the_plugin_needs_and_no_other(self) -> None:
        def skill(text: str) -> Callable[[], None]:
            return self.add("skills/gripper-setup/SKILL.md", text.encode())

        self.expect(
            "uv-version",
            {
                "README without a version": self.add("README.md", README.replace(FLOOR_TEXT, "").encode()),
                "README with an older version": self.add(
                    "README.md", README.replace(check.UV_FLOOR, "0.6.10").encode()
                ),
                "README with the right version and an older one": self.add(
                    "README.md", f"{README}Older uv 0.6.10 fails.\n".encode()
                ),
                "skill without a version": skill(SKILL.replace(f"uv {check.UV_FLOOR} or later", "uv")),
                "skill with an older version": skill(SKILL.replace(check.UV_FLOOR, "0.6.10")),
                "skill with the right version and a newer one": skill(f"{SKILL}Or uv 0.13.13.\n"),
            },
        )

    def test_the_file_the_floor_leg_installs_from_pins_the_floor_and_nothing_else(self) -> None:
        def floor_file(text: str) -> Callable[[], None]:
            return self.add(".github/uv-floor/requirements.txt", text.encode(), under="root")

        self.expect(
            "uv-floor-file",
            {
                "another version": floor_file(FLOOR_FILE.replace(check.UV_FLOOR, "0.6.10")),
                "a newer version": floor_file(FLOOR_FILE.replace(check.UV_FLOOR, "0.13.13")),
                "no pin": floor_file("# nothing\n"),
                "an empty file": floor_file(""),
                "another package": floor_file(FLOOR_FILE.replace("uv==", "uvx==")),
                "a second package": floor_file(f"{FLOOR_FILE}anyio==4.16.0 \\\n    --hash=sha256:{'1' * 64}\n"),
                "a second uv": floor_file(f"{FLOOR_FILE}uv==0.6.10 \\\n    --hash=sha256:{'1' * 64}\n"),
                "not UTF-8": self.add(".github/uv-floor/requirements.txt", b"\xff\xfe", under="root"),
            },
        )

    def test_a_missing_floor_file_is_a_finding(self) -> None:
        self.build()
        (self.root / ".github" / "uv-floor" / "requirements.txt").unlink()
        self.assertEqual(self.rules(), {"uv-floor-file"})

    def test_a_header_and_comments_do_not_count_as_pins(self) -> None:
        self.build()
        self.add(
            ".github/uv-floor/requirements.txt",
            f"# uv==0.6.10 is not it\n{FLOOR_FILE}    # via nothing\n".encode(),
            under="root",
        )()
        self.assertEqual(self.rules(), set())

    def test_other_version_numbers_are_not_read_as_the_uv_version(self) -> None:
        for label, text in {
            "version at the end of a sentence": README.replace(
                f"uv {check.UV_FLOOR} or later.", f"uv {check.UV_FLOOR}."
            ),
            "other programs": f"{README}Claude Code 2.1.246 or later runs Python 3.12.10, plugin 1.0.1 and 10.0.1.\n"
            "Build 2.0.1.2 and 0.6.10.1 are other programs.\n",
        }.items():
            with self.subTest(label):
                self.build()
                self.add("README.md", text.encode())()
                self.assertEqual(self.rules(), set())

    def test_a_pin_that_moves_on_leaves_the_readme_behind(self) -> None:
        self.build()
        self.set_pin("3.3.0")()
        self.assertEqual(self.rules(), {"readme"})

    def test_the_readme_may_end_a_sentence_with_the_pin_or_name_another_package(self) -> None:
        for label, text in {
            "pin at the end of a sentence": f"Run uvx robotiq-mcp==3.2.0.\n{COMMAND_TEXT}{FLOOR_TEXT}{HOSTS_TEXT}",
            "package with a longer name": f"{README}See my-robotiq-mcp==1.0.0.\n",
        }.items():
            with self.subTest(label):
                self.build()
                self.add("README.md", text.encode())()
                self.assertEqual(self.rules(), set())

    def quote_notice(
        self, readme: str = f"{README}> {NOTICE}\n", backend: str | None = BACKEND, version: str = "3.2.0\n"
    ) -> Callable[[], None]:
        def apply() -> None:
            (self.root / "VERSION").write_text(version)
            if backend is not None:
                self.add("grippers/mcp/robotiq_mcp/backend.py", backend.encode(), under="root")()
            self.add("README.md", readme.encode())()

        return apply

    def test_the_readme_quotes_the_notice_of_the_server_the_pin_names(self) -> None:
        self.expect(
            "notice",
            {
                "README without the notice": self.quote_notice(readme=README),
                "README with another notice": self.quote_notice(readme=f"{README}> Be careful.\n"),
                "README with a changed word": self.quote_notice(
                    readme=f"{README}> {NOTICE.replace('fingers', 'hands')}\n"
                ),
                "server without a backend file": self.quote_notice(backend=None),
                "backend without the notice": self.quote_notice(backend="OTHER = 'x'\n"),
                "backend that does not parse": self.quote_notice(backend="SAFETY_NOTICE = (\n"),
                "notice that is not a string": self.quote_notice(backend="SAFETY_NOTICE = 3\n"),
                "notice built at run time": self.quote_notice(backend='SAFETY_NOTICE = "a" + str(1)\n'),
            },
        )

    def test_the_notice_may_be_spaced_differently_in_the_readme(self) -> None:
        self.build()
        self.quote_notice(readme=f"{README}> This is  a gripper.\nKeep clear of the fingers.\n")()
        self.assertEqual(self.rules(), set())

    def test_the_notice_is_compared_only_when_the_pin_is_the_version_of_the_repository(self) -> None:
        self.build()
        self.quote_notice(readme=README, version="3.3.0\n")()
        self.assertEqual(self.rules(), set())

    def test_the_manifest_declares_the_hosts_it_reaches(self) -> None:
        self.expect(
            "hosts",
            {
                "missing": self.set_manifest(lambda d: d.pop("network")),
                "empty": self.set_manifest(lambda d: d.update(network={"hosts": []})),
                "not a list of names": self.set_manifest(lambda d: d.update(network={"hosts": [1]})),
                "empty name": self.set_manifest(lambda d: d.update(network={"hosts": ["pypi.org", ""]})),
                "a string": self.set_manifest(lambda d: d.update(network={"hosts": "pypi.org"})),
                "without the host of the wheels": self.set_manifest(
                    lambda d: d.update(network={"hosts": ["pypi.org"]})
                ),
            },
        )

    def test_the_hosts_are_stated_in_the_readme_and_the_privacy_policy(self) -> None:
        self.expect(
            "hosts",
            {
                "README without a host": self.add("README.md", README.replace("pypi.org", "elsewhere").encode()),
                "privacy policy without a host": self.add(
                    "claude-plugin/PRIVACY.md",
                    HOSTS_TEXT.replace("files.pythonhosted.org", "elsewhere").encode(),
                    under="root",
                ),
            },
        )

    def test_no_file_holds_a_credential(self) -> None:
        self.expect(
            "secrets",
            {
                "anthropic key": self.add("README.md", (README + "key sk-ant-" + "a" * 36).encode()),
                "anthropic key with hyphens": self.add("README.md", (README + "sk-ant-api03-" + "a" * 40).encode()),
                "github token": self.add("README.md", (README + "token ghp_" + "a" * 36).encode()),
                "github server token": self.add("README.md", (README + "ghs_" + "a" * 36).encode()),
                "github user token": self.add("README.md", (README + "ghu_" + "a" * 36).encode()),
                "aws key": self.add("README.md", (README + "AKIA" + "A" * 16).encode()),
                "aws example key": self.add("README.md", (README + "AKIAIOSFODNN7EXAMPLE").encode()),
            },
        )

    def test_the_icon_is_a_square_png_between_512_and_2048_pixels(self) -> None:
        def icon(data: bytes) -> Callable[[], None]:
            return self.add("assets/robotiq-logo.png", data)

        signature = b"\x89PNG\r\n\x1a\n"
        self.expect(
            "icon",
            {
                "not declared": self.set_manifest(lambda d: d.pop("icon")),
                "missing file": self.set_manifest(lambda d: d.update(icon="./assets/other.png")),
                "not a png": icon(b"GIF89a"),
                "signature only": icon(signature[:4]),
                "truncated png": icon(signature + b"\0" * 8),
                "not square": icon(png(512, 600)),
                "too small": icon(png(511, 511)),
                "too large": icon(png(2049, 2049)),
                "over 2 MiB": icon(png(512, 512) + b"\0" * 2_097_152),
            },
        )
        self.build()
        icon(png(2048, 2048))()
        self.assertEqual(self.rules(), set())

    def test_a_deleted_icon_is_reported_as_a_missing_file_and_a_missing_icon(self) -> None:
        self.build()
        (self.plugin / "assets" / "robotiq-logo.png").unlink()
        self.assertEqual(self.rules(), {"files", "icon"})

    def test_a_missing_file_is_reported_as_a_structure_problem(self) -> None:
        self.build()
        self.servers.unlink()
        self.assertEqual(self.rules(), {"structure"})

    def test_a_missing_or_unreadable_project_or_lock_is_reported_as_a_structure_problem(self) -> None:
        self.expect(
            "structure",
            {
                "no project file": lambda: self.project.unlink(),
                "no lock file": lambda: self.lock.unlink(),
                "project that is not TOML": self.set_project("[project\n"),
                "lock that is not TOML": self.set_lock("[[package\n"),
                "lock that is not text": self.add("uv.lock", b"\xff\xfe\x00\x01"),
            },
        )

    def test_invalid_json_is_reported_as_a_structure_problem(self) -> None:
        self.build()
        self.manifest.write_text("{")
        self.assertEqual(self.rules(), {"structure"})

    def test_a_servers_file_of_the_wrong_shape_is_reported_as_a_structure_problem(self) -> None:
        self.expect(
            "structure",
            {
                "servers file is a list": lambda: write_json(self.servers, []),
                "servers entry is a list": lambda: write_json(self.servers, {"mcpServers": ["gripper"]}),
                "server is a list": lambda: write_json(self.servers, {"mcpServers": {"gripper": []}}),
            },
        )

    def test_json_of_the_wrong_shape_is_reported_as_a_structure_problem(self) -> None:
        self.expect(
            "structure",
            {
                "manifest is a list": lambda: write_json(self.manifest, []),
                "author is a string": self.set_manifest(lambda d: d.update(author="Robotiq")),
                "keywords is null": self.set_manifest(lambda d: d.update(keywords=None)),
                "name is a list": self.set_manifest(lambda d: d.update(name=["a"])),
                "network is a string": self.set_manifest(lambda d: d.update(network="x")),
                "marketplace is a list": lambda: write_json(self.marketplace, []),
                "plugins are strings": self.set_marketplace(lambda d: d.update(plugins=["a"])),
            },
        )


if __name__ == "__main__":
    unittest.main()
