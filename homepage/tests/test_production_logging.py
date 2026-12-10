"""
Logging configuration of ``config.settings.production``.

``django.setup()`` applies ``LOGGING`` with ``dictConfig``, so each case runs in
a fresh process with dummy deploy-only environment variables and reads what
the application loggers write to stderr (the journal in production).
"""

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

APP_LOGGERS = ["cast", "cast.feeds", "indieweb", "homepage.micropub"]

PROBE = """
import logging
import sys

import django

django.setup()
for name in sys.argv[1:]:
    logger = logging.getLogger(name)
    logger.debug("probe-debug %s", name)
    logger.info("probe-info %s", name)
    logger.warning("probe-warning %s", name)
"""


def run_logging_probe(tmp_path, **extra_env):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path)
    env.update(extra_env)
    result = subprocess.run(
        [sys.executable, "-c", PROBE, *APP_LOGGERS],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stderr.splitlines()


def count_lines(lines, message):
    return sum(1 for line in lines if line.endswith(message))


@pytest.mark.parametrize("name", APP_LOGGERS)
def test_application_log_lines_appear_once_from_info(tmp_path, name):
    lines = run_logging_probe(tmp_path)

    assert count_lines(lines, f"probe-info {name}") == 1
    assert count_lines(lines, f"probe-warning {name}") == 1
    assert count_lines(lines, f"probe-debug {name}") == 0


def test_application_log_level_comes_from_the_environment(tmp_path):
    lines = run_logging_probe(tmp_path, DJANGO_APP_LOG_LEVEL="DEBUG")

    for name in APP_LOGGERS:
        assert count_lines(lines, f"probe-debug {name}") == 1
        assert count_lines(lines, f"probe-info {name}") == 1
