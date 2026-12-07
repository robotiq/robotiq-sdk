import re
import tomllib
from pathlib import Path

REPOSITORY_VERSION = (Path(__file__).parents[3] / "VERSION").read_text().strip()
DEPENDENCIES = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["dependencies"]


def test_the_bindings_are_pinned_to_the_repository_version():
    assert f"robotiq-grippers=={REPOSITORY_VERSION}" in DEPENDENCIES


def test_every_dependency_is_pinned_to_an_exact_version():
    assert [dependency for dependency in DEPENDENCIES if not re.fullmatch(r"[\w.-]+==\d+(\.\d+)*", dependency)] == []
