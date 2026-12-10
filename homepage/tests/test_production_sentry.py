"""
Sentry privacy options of ``config.settings.production``.

The production settings need deploy-only environment variables, so they are
loaded in a subprocess with dummy values instead of being imported here.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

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
import django
import sentry_sdk

django.setup()
options = sentry_sdk.get_client().options
print(json.dumps({
    "send_default_pii": options["send_default_pii"],
    "max_request_body_size": options["max_request_body_size"],
    "before_send": getattr(options["before_send"], "__qualname__", None),
    "before_send_transaction": getattr(options["before_send_transaction"], "__qualname__", None),
    "include_local_variables": options["include_local_variables"],
    "profiles_sample_rate": options["profiles_sample_rate"],
    "experiments": options["_experiments"],
}))
"""


def load_production_sentry_options(tmp_path):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path)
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


def test_production_sentry_does_not_send_pii_or_request_bodies(tmp_path):
    options = load_production_sentry_options(tmp_path)

    assert options["send_default_pii"] is False
    assert options["max_request_body_size"] == "never"


def test_production_sentry_scrubs_newsletter_tokens(tmp_path):
    options = load_production_sentry_options(tmp_path)

    assert options["before_send"] == "scrub_newsletter_tokens"
    assert options["before_send_transaction"] == "drop_newsletter_transactions"
    assert options["include_local_variables"] is False


def test_production_sentry_sets_the_profile_rate_as_a_regular_option(tmp_path):
    options = load_production_sentry_options(tmp_path)

    assert options["profiles_sample_rate"] == 0.01
    assert "profiles_sample_rate" not in options["experiments"]
