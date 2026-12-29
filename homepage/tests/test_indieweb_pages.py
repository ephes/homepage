"""The pages of django-indieweb have no Wagtail page in their context and must render in every theme."""

import pytest
from cast.models import TemplateBaseDirectory
from django.urls import reverse
from indieweb.models import Profile
from wagtail.models import Locale, Page, Site

ME = "https://wersdoerfer.de/jochen/"
# Without cast-vue, which has no built files in the test settings, and plain, which has no block "content".
THEMES = ["bootstrap4", "bootstrap5", "react", "svelte", "webcomponents"]


@pytest.fixture
def owner_client(client, django_user_model):
    owner = django_user_model.objects.create_user("owner", password="synthetic")
    Profile.objects.create(user=owner, url=ME)
    client.force_login(owner)
    return client


@pytest.fixture(params=THEMES)
def theme(request, db):
    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    TemplateBaseDirectory.objects.create(site=site, name=request.param)
    return request.param


def test_consent_page_of_indieauth_renders(theme, owner_client):
    params = {
        "client_id": "https://client.example/",
        "redirect_uri": "https://client.example/callback",
        "state": "synthetic-state",
        "me": ME,
        "scope": "create",
    }
    response = owner_client.get(reverse("indieweb:auth"), params)
    assert response.status_code == 200
    html = response.content.decode()
    assert 'value="approve"' in html
    if theme in ("bootstrap5", "webcomponents"):
        assert "<title>testserver</title>" in html


def test_token_page_renders(theme, owner_client):
    response = owner_client.get(reverse("indieweb:tokens"))
    assert response.status_code == 200
