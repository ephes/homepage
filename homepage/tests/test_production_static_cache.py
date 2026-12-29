"""Which static files browsers keep for good on the servers (``WHITENOISE_IMMUTABLE_FILE_TEST``)."""

import json
import os
import re
import subprocess
import sys

import pytest
from django.contrib.staticfiles import finders

from .test_production_sentry import DUMMY_PRODUCTION_ENV, REPO_ROOT

BUILDS = ("cast/vite", "cast_bootstrap5/vite", "cast_vue", "cast_react", "cast_svelte")


@pytest.fixture(scope="module")
def immutable(tmp_path_factory):
    env = {**os.environ, **DUMMY_PRODUCTION_ENV, "DJANGO_CACHE_LOCATION": str(tmp_path_factory.mktemp("cache"))}
    code = "from django.conf import settings; print(settings.WHITENOISE_IMMUTABLE_FILE_TEST)"
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=120, check=True
    )
    # WhiteNoise searches the URL with the expression.
    return re.compile(result.stdout.strip().splitlines()[-1]).search


@pytest.mark.parametrize("build", BUILDS)
def test_files_of_the_theme_builds_are_kept(immutable, build):
    with open(finders.find(f"{build}/manifest.json")) as manifest:
        chunks = json.load(manifest).values()
    files = {name for chunk in chunks for name in (chunk["file"], *chunk.get("css", []), *chunk.get("assets", []))}

    assert files
    assert [name for name in files if not immutable(f"/static/{build}/{name}")] == []


@pytest.mark.parametrize("name", ["css/homepage.55e7cbb9ba48.css", "cast_vue/main-BVo3lt26.0123456789ab.js"])
def test_files_with_the_checksum_of_django_are_kept(immutable, name):
    assert immutable(f"/static/{name}")


def test_files_without_a_checksum_are_not_kept(immutable):
    names = [name for finder in finders.get_finders() for name, _ in finder.list([])]
    # Names of the builds have a checksum; the other files of the packages and this site have none.
    kept = [name for name in names if immutable(f"/static/{name}") and not name.startswith(tuple(BUILDS))]

    assert len(names) > 100
    assert kept == []
    for name in ("cast_react/appearance.js", "cast_vue/manifest.json", "cast/vite/some-long-filename.js"):
        assert not immutable(f"/static/{name}")
