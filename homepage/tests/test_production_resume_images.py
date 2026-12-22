"""
Only the production site may delete replaced resume images.

Staging and local checkouts use the same media bucket with their own copy of the
database. The production settings need deploy-only environment variables, so they
are loaded in a subprocess with dummy values.
"""

import os
import subprocess
import sys

import pytest
from django.conf import settings
from django_resume.images import DELETE_REPLACED_IMAGES_SETTING

from .test_production_sentry import DUMMY_PRODUCTION_ENV, REPO_ROOT

PROBE = f"""
import django
from django.conf import settings

django.setup()
print(getattr(settings, "{DELETE_REPLACED_IMAGES_SETTING}", None))
"""


@pytest.mark.parametrize(
    ("environment", "deletes"),
    [("production", "True"), ("staging", "False"), (None, "False")],
)
def test_only_the_production_site_deletes_replaced_images(tmp_path, environment, deletes):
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
    assert result.stdout.strip().splitlines()[-1] == deletes


def test_other_settings_never_delete_images():
    assert getattr(settings, DELETE_REPLACED_IMAGES_SETTING, False) is False
