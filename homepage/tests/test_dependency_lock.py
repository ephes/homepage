"""Security floors of locked dependencies.

The lock, not the ``pyproject.toml`` range, decides what production installs.
Wagtail 8.1.1 (2026-12-07) fixes a stored XSS through TableBlock and an
information disclosure when copying pages recursively, among others.
django-allauth 65.23.0 fixes a rate-limit bypass through IPv4-mapped IPv6
addresses (65.21.1 one through rate-limit windows sharing a cache entry), and
gunicorn 27.0.0 rejects more malformed requests that enable request smuggling.
docutils (docs build only, not in production) 0.23.1 fixes a TeX injection
through image URIs and an XSS through image alt texts. sqlparse 0.6.1 fixes
CVE-2026-112307.
"""

import tomllib
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet

LOCKFILE = Path(__file__).resolve().parents[2] / "uv.lock"


@pytest.mark.parametrize(
    "name, floor",
    [
        ("wagtail", "~=8.1.1"),
        ("django-allauth", ">=65.23.0"),
        ("gunicorn", ">=27.0.0"),
        ("docutils", ">=0.23.1"),
        ("sqlparse", ">=0.6.1"),
    ],
)
def test_locked_version_meets_security_floor(name, floor):
    with LOCKFILE.open("rb") as lockfile:
        packages = tomllib.load(lockfile)["package"]
    versions = [package["version"] for package in packages if package["name"] == name]
    assert versions
    for version in versions:
        assert version in SpecifierSet(floor)
