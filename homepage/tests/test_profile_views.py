import pytest
from cast.models import TemplateBaseDirectory
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from wagtail.models import Locale, Page, Site

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("usernames", [("jochen", "katharina"), ("jochen",), ("katharina",), ()])
def test_home_reads_profiles_together_and_renders_with_missing_profiles(client, django_user_model, usernames):
    profiles = {username: django_user_model.objects.create_user(username=username) for username in usernames}

    with CaptureQueriesContext(connection) as queries:
        response = client.get(reverse("home"))

    assert response.status_code == 200
    assert response.context["jochen"] == profiles.get("jochen")
    assert response.context["katharina"] == profiles.get("katharina")
    assert (b'class="h-card"' in response.content) == ("jochen" in profiles)
    # Without a profile the card shows no photo; it never loads a third-party placeholder image.
    assert b"placeholder.com" not in response.content

    user_table = connection.ops.quote_name(django_user_model._meta.db_table)
    profile_queries = [query["sql"] for query in queries if f"FROM {user_table}" in query["sql"]]
    assert len(profile_queries) == 1, profile_queries


def test_jochen_profile_is_404_without_the_user(client):
    response = client.get(reverse("jochen"))
    assert response.status_code == 404


def test_jochen_profile_renders_for_the_user(client):
    user = get_user_model().objects.create_user(username="jochen", name="Jochen Wersdörfer")
    response = client.get(reverse("jochen"))
    assert response.status_code == 200
    assert response.context["user"] == user
    # The date of the text below it, not the date of the visit
    assert b"Last updated: July 26, 2025" in response.content


def test_katharina_page_has_a_heading(client):
    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    site = Site.objects.first() or Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    TemplateBaseDirectory.objects.update_or_create(site=site, defaults={"name": "bootstrap5"})

    assert b">Katharina Wersd\xc3\xb6rfer</h1>" in client.get(reverse("katharina")).content
