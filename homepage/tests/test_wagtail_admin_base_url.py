"""``WAGTAILADMIN_BASE_URL`` is the site's address, not the admin's path.

Wagtail puts it in front of absolute paths in notification mails. The
production settings are loaded in a subprocess, see
``test_production_database``.
"""

import os
import subprocess
import sys

import pytest
from django.template import Context, Template
from django.urls import reverse

from .test_production_database import DUMMY_PRODUCTION_ENV, REPO_ROOT

# The way Wagtail's notification mail templates build their links.
MAIL_LINK = "{% load wagtailadmin_tags %}{% base_url_setting %}{% url 'wagtailadmin_pages:edit' 12 %}"


def test_notification_mail_links_are_absolute_urls():
    assert reverse("wagtailadmin_home") == "/cms/"
    assert Template(MAIL_LINK).render(Context()) == "http://localhost:8000/cms/pages/12/edit/"


@pytest.mark.parametrize(
    ("allowed_hosts", "expected"),
    [
        (None, "https://wersdoerfer.de"),
        ("blog.example.test,design.example.test,localhost", "https://blog.example.test"),
    ],
)
def test_production_base_url_is_the_main_host(tmp_path, allowed_hosts, expected):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path)
    if allowed_hosts:
        env["DJANGO_ALLOWED_HOSTS"] = allowed_hosts
    result = subprocess.run(
        [sys.executable, "-c", "from django.conf import settings; print(settings.WAGTAILADMIN_BASE_URL)"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == expected
