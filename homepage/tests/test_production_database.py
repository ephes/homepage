"""
Database connection options of ``config.settings.production``.

The production settings need deploy-only environment variables, so they are
loaded in a subprocess with dummy values instead of being imported here.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

DUMMY_PRODUCTION_ENV = {
    "DJANGO_SETTINGS_MODULE": "config.settings.production",
    "DJANGO_READ_DOT_ENV_FILE": "False",
    "DJANGO_SECRET_KEY": "test-only",
    "DATABASE_URL": "postgres:///unused",
    "DJANGO_AWS_ACCESS_KEY_ID": "test-only",
    "DJANGO_AWS_SECRET_ACCESS_KEY": "test-only",
    "DJANGO_AWS_STORAGE_BUCKET_NAME": "test-only",
    "CLOUDFRONT_DOMAIN": "cdn.example.invalid",
    "DJANGO_MAILGUN_API_KEY": "test-only",
    "MAILGUN_SENDER_DOMAIN": "mg.example.invalid",
    "DJANGO_SENTRY_DSN": "",
    "DJANGO_ADMIN_URL": "admin/",
}

PROBE = """
import json

from django.conf import settings

default = settings.DATABASES["default"]
print(json.dumps({
    "CONN_MAX_AGE": default.get("CONN_MAX_AGE"),
    "CONN_HEALTH_CHECKS": default.get("CONN_HEALTH_CHECKS"),
    "ATOMIC_REQUESTS": default.get("ATOMIC_REQUESTS"),
    "OPTIONS": default.get("OPTIONS"),
    "aliases": sorted(settings.DATABASES),
}))
"""


def load_production_database_options(tmp_path, **extra_env):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path)
    env.update(extra_env)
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
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_production_database_reuses_checked_connections_without_atomic_requests(tmp_path):
    options = load_production_database_options(tmp_path)

    assert options == {
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        "ATOMIC_REQUESTS": False,
        "OPTIONS": {"server_side_binding": True, "prepare_threshold": 2},
        "aliases": ["default"],
    }


def test_production_uses_a_legacy_database_only_if_it_is_named(tmp_path):
    options = load_production_database_options(tmp_path, LEGACY_DATABASE_URL="postgres:///legacy")

    assert options["aliases"] == ["default", "legacy"]


@pytest.mark.parametrize("value, expected", [("0", 0), ("300", 300)])
def test_production_connection_age_comes_from_the_environment(tmp_path, value, expected):
    options = load_production_database_options(tmp_path, DJANGO_CONN_MAX_AGE=value)

    assert options["CONN_MAX_AGE"] == expected
