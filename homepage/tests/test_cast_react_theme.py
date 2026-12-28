"""The React theme (cast-react) is installed and offered in django-cast's theme chooser."""

from pathlib import Path

import cast_react
import pytest
from cast.models.theme import get_template_base_dir_choices
from django.conf import settings
from django.template.loader import get_template
from django.urls import resolve


def test_react_theme_is_offered():
    assert "cast_react.apps.CastReactConfig" in settings.INSTALLED_APPS
    assert ("react", "React") in get_template_base_dir_choices()


def test_react_theme_templates_and_bundle_are_available():
    get_template("cast/react/base.html")
    get_template("cast/react/post_body.html")
    manifest = Path(cast_react.__file__).parent / "static" / "cast_react" / "manifest.json"
    assert manifest.is_file()


@pytest.mark.django_db
def test_blog_and_post_render_with_the_react_theme(client):
    from cast import devdata
    from wagtail.models import Locale, Page, Site

    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    blog = devdata.create_blog(owner=devdata.create_user(name="react-theme"), site=site)
    blog.template_base_dir = "react"
    blog.save()
    post = devdata.create_post(blog=blog)

    index = client.get(blog.url)
    assert index.status_code == 200
    assert post.title in index.content.decode()  # rendered by Django, not in the browser
    assert "cast_react/main-" in index.content.decode()
    detail = client.get(post.url)
    assert detail.status_code == 200
    assert f">{post.title}</h1>" in detail.content.decode()


@pytest.mark.django_db
def test_theme_chooser_page_renders_with_react_selected(client):
    from django.urls import reverse
    from wagtail.models import Locale, Page, Site

    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)

    chooser = reverse("cast:select-theme")
    assert client.post(chooser, {"template_base_dir": "react", "next": "/"}).status_code == 302
    response = client.get(chooser)
    assert response.status_code == 200
    content = response.content.decode()
    assert 'class="cr-row cr-page"' in content  # cast-react's page layout
    assert "<title>Select Theme</title>" in content


def test_first_pictures_of_a_post_come_from_this_site():
    assert resolve("/cast-react/picture/1/a.webp").view_name == "cast_react:picture"
