from pathlib import Path

from robotiq_mcp import __version__

REPOSITORY_VERSION = (Path(__file__).parents[3] / "VERSION").read_text().strip()


def test_the_package_version_is_the_repository_version():
    assert __version__ == REPOSITORY_VERSION


def test_the_licence_shipped_with_the_package_is_the_repository_licence():
    shipped = (Path(__file__).parents[1] / "LICENSE").read_text()

    assert shipped == (Path(__file__).parents[3] / "LICENSE").read_text()
