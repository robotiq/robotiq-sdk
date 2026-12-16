import re
import tomllib
from pathlib import Path

from packaging.requirements import Requirement

DEPENDENCIES = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["dependencies"]
INTEL_MACOS = {"sys_platform": "darwin", "platform_machine": "x86_64"}
OTHER_PLATFORMS = (
    {**INTEL_MACOS, "platform_machine": "arm64"},
    {**INTEL_MACOS, "sys_platform": "linux"},
    {**INTEL_MACOS, "sys_platform": "win32", "platform_machine": "AMD64"},
)
HELD_FOR_INTEL_MACOS = ("cryptography", "caio")


def exact(dependency):
    return re.fullmatch(r"[\w.-]+==\d+(\.\d+)*", dependency) is not None


def test_every_dependency_but_the_ones_held_for_an_intel_mac_is_pinned_to_an_exact_version():
    assert [d for d in DEPENDENCIES if not exact(d) and Requirement(d).name not in HELD_FOR_INTEL_MACOS] == []


def test_cryptography_is_held_to_a_release_that_has_an_intel_macos_wheel():
    [requirement] = [Requirement(d) for d in DEPENDENCIES if Requirement(d).name == "cryptography"]
    assert "48.0.1" in requirement.specifier
    assert not any(version in requirement.specifier for version in ("49.0.0", "50.0.2", "51.0.1"))


def test_the_hold_on_cryptography_applies_on_an_intel_mac_only():
    [requirement] = [Requirement(d) for d in DEPENDENCIES if Requirement(d).name == "cryptography"]
    assert requirement.marker.evaluate(INTEL_MACOS)
    for other in OTHER_PLATFORMS:
        assert not requirement.marker.evaluate(other), other


def test_caio_is_held_to_a_release_that_has_an_intel_macos_wheel():
    [requirement] = [Requirement(d) for d in DEPENDENCIES if Requirement(d).name == "caio"]
    assert "0.13.0" in requirement.specifier
    assert not any(version in requirement.specifier for version in ("1.0.0", "1.0.1", "2.0.0"))


def test_the_hold_on_caio_applies_on_an_intel_mac_only():
    [requirement] = [Requirement(d) for d in DEPENDENCIES if Requirement(d).name == "caio"]
    assert requirement.marker.evaluate(INTEL_MACOS)
    for other in OTHER_PLATFORMS:
        assert not requirement.marker.evaluate(other), other
