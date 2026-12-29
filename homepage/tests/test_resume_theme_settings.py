"""django-resume on this site: JSON Resume themes and frozen versions."""

from pathlib import Path

import pytest
from django.conf import settings
from django.urls import reverse
from django_resume.formats.json_resume import themes
from django_resume.models import Resume
from django_resume.snapshots import create_snapshot

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_theme_cache_is_the_directory_the_deploy_keeps():
    # ops-control excludes this directory from the rsync and fills it with
    # ``manage.py install_json_resume_catalog_themes``.
    assert Path(settings.DJANGO_RESUME_JSON_RESUME_THEME_DIR) == REPO_ROOT / ".django-resume-jsonresume-themes"
    assert themes._cache_path() == REPO_ROOT / ".django-resume-jsonresume-themes"


def test_owners_cannot_trigger_npm_installs():
    assert themes.catalog_theme_install_allowed() is False
    assert themes.dynamic_theme_install_allowed() is False


@pytest.mark.django_db
@pytest.mark.parametrize("extension, start", [("docx", b"PK"), ("pdf", b"%PDF-")])
def test_owner_downloads_a_frozen_version(client, django_user_model, extension, start):
    # The PDF needs the ``pdf`` extra of django-resume; without it the answer is 404.
    owner = django_user_model.objects.create_user(username="owner")
    resume = Resume.objects.create(name="Some Person", slug="some-person", owner=owner)
    snapshot = create_snapshot(resume)
    client.force_login(owner)

    response = client.get(reverse(f"resume:snapshot-{extension}", args=[snapshot.pk]))

    assert response.status_code == 200
    assert response.content.startswith(start)
