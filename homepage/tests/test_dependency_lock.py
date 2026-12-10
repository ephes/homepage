"""Security floors of locked dependencies.

The lock, not the ``pyproject.toml`` range, decides what production installs.
Wagtail 8.1.1 (2026-12-07) fixes a stored XSS through TableBlock and an
information disclosure when copying pages recursively, among others.
"""

import tomllib
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet

LOCKFILE = Path(__file__).resolve().parents[2] / "uv.lock"


@pytest.mark.parametrize("name, floor", [("wagtail", "~=8.1.1")])
def test_locked_version_meets_security_floor(name, floor):
    with LOCKFILE.open("rb") as lockfile:
        packages = tomllib.load(lockfile)["package"]
    versions = [package["version"] for package in packages if package["name"] == name]
    assert versions
    for version in versions:
        assert version in SpecifierSet(floor)
