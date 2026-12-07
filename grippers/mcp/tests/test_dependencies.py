import re
import tomllib
from pathlib import Path

DEPENDENCIES = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["dependencies"]


def test_every_dependency_is_pinned_to_an_exact_version():
    assert [dependency for dependency in DEPENDENCIES if not re.fullmatch(r"[\w.-]+==\d+(\.\d+)*", dependency)] == []
