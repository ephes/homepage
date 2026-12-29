"""
Only staging has the page "Post photos" of the CMS.

Staging and production run the same settings module. It needs deploy-only environment
variables, so it is loaded in a subprocess with dummy values.
"""

import os
import subprocess
import sys

import pytest
from django.conf import settings

from .test_production_sentry import DUMMY_PRODUCTION_ENV, REPO_ROOT

PROBE = """
import django

django.setup()

from cast.views.photos import photos_are_offered

print(photos_are_offered())
"""


@pytest.mark.parametrize(
    ("environment", "offered"),
    [("production", "False"), ("staging", "True"), (None, "False")],
)
def test_only_staging_offers_to_post_photos(tmp_path, environment, offered):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path)
    if environment is not None:
        env["DJANGO_SENTRY_ENVIRONMENT"] = environment

    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == offered


def test_other_settings_do_not_offer_to_post_photos():
    assert settings.CAST_POST_PHOTOS is False
