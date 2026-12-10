"""Head metadata of /, /jochen/, /katharina/ and the blog lists (docs/seo.rst).

Uses the fixtures of ``test_canonical_and_sitemap``: the main site serves the
blogs below ``/blogs/`` with the Bootstrap 5 theme, as in production.
"""

import pytest
from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.urls import reverse
from wagtail.images import get_image_model
from wagtail.images.tests.utils import get_test_image_file
from wagtail.models import Collection

from .test_canonical_and_sitemap import blog, home, owner  # noqa: F401

pytestmark = pytest.mark.django_db


def head_of(response):
    assert response.status_code == 200
    return BeautifulSoup(response.content, "html.parser").head


def meta(head, **attrs):
    """The ``content`` of every ``<meta>`` tag with these attributes."""
    return [tag["content"] for tag in head.find_all("meta", attrs=attrs)]


@pytest.mark.parametrize(
    "url_name, title, description",
    [
        ("home", "Welcome - Wersdörfer Family", "The digital home of Jochen and Katharina"),
        ("jochen", "Jochen", "Jochen Wersdörfer · Software Developer · Python Podcaster"),
        ("katharina", "Katharina", "Katharina Wersdörfer · Digital Creative"),
    ],
)
def test_django_pages_have_one_description_and_website_card(client, home, url_name, title, description):  # noqa: F811
    get_user_model().objects.create_user(username="jochen")
    path = reverse(url_name)

    head = head_of(client.get(f"{path}?utm_source=test"))

    assert head.title.string == title
    assert meta(head, name="description") == [description]
    assert len(meta(head, name="author")) == 1 and meta(head, name="author")[0]
    assert len(head.find_all("meta", charset=True)) == 1
    assert meta(head, property="og:title") == [title]
    assert meta(head, property="og:description") == [description]
    assert meta(head, property="og:url") == [f"http://testserver{path}"]
    assert meta(head, property="og:type") == ["website"]
    assert meta(head, property="og:site_name") == ["Wersdörfer Family"]


def test_blog_list_has_website_card_matching_its_head(client, blog):  # noqa: F811
    blog.search_description = "Mostly <b>weeknotes</b> and links."
    blog.save_revision().publish()

    head = head_of(client.get("/blogs/synthetic_blog/?page=1&utm_source=test"))

    assert meta(head, name="description") == ["Mostly weeknotes and links."]
    assert meta(head, property="og:description") == ["Mostly weeknotes and links."]
    assert meta(head, name="twitter:description") == ["Mostly weeknotes and links."]
    assert meta(head, property="og:title") == [head.title.string] == ["Synthetic Blog"]
    assert meta(head, property="og:url") == [head.find("link", rel="canonical")["href"]]
    assert meta(head, property="og:type") == ["website"]
    assert meta(head, property="og:site_name") == ["Synthetic Blog"]
    assert meta(head, name="twitter:card") == ["summary"]
    assert meta(head, property="og:image") == []


def cover_image(**kwargs):
    if Collection.get_first_root_node() is None:
        Collection.add_root(instance=Collection(name="Root"))
    return get_image_model().objects.create(title="cover", file=get_test_image_file(**kwargs))


def test_blog_list_card_uses_the_social_cover_rendition(client, blog):  # noqa: F811
    blog.cover_image = cover_image(size=(1600, 900))
    blog.cover_alt_text = "Topographic lines"
    blog.save_revision().publish()

    head = head_of(client.get("/blogs/synthetic_blog/"))

    (image_url,) = meta(head, property="og:image")
    assert image_url.startswith("http://testserver/") and image_url.endswith(".jpg")
    assert meta(head, name="twitter:image") == [image_url]
    assert meta(head, property="og:image:type") == ["image/jpeg"]
    assert meta(head, property="og:image:width") == ["1200"]
    assert meta(head, property="og:image:height") == ["630"]
    assert meta(head, property="og:image:alt") == ["Topographic lines"]
    assert meta(head, name="twitter:card") == ["summary_large_image"]


def test_blog_list_without_readable_cover_file_names_no_image(client, blog, caplog):  # noqa: F811
    cover = cover_image()
    cover.file.storage.delete(cover.file.name)
    blog.cover_image = cover
    blog.save_revision().publish()

    head = head_of(client.get("/blogs/synthetic_blog/"))

    assert meta(head, property="og:image") == []
    assert meta(head, name="twitter:card") == ["summary"]
    assert "no social rendition for cover image" in caplog.text


class FileWithoutName:
    def __getattr__(self, name):
        raise ValueError("The 'file' attribute has no file associated with it.")


@pytest.mark.parametrize(
    "failure",
    [
        PermissionError("403 Forbidden"),  # a storage error, not a SourceImageIOError
        None,  # an existing rendition whose file has no name: reading its URL fails
    ],
)
def test_blog_list_survives_a_failing_cover_rendition(client, blog, caplog, monkeypatch, failure):  # noqa: F811
    blog.cover_image = cover_image()
    blog.save_revision().publish()

    def get_rendition(*args, **kwargs):
        if failure is not None:
            raise failure
        return FileWithoutName()

    monkeypatch.setattr(get_image_model(), "get_rendition", get_rendition)

    head = head_of(client.get("/blogs/synthetic_blog/"))

    assert meta(head, property="og:image") == []
    assert "no social rendition for cover image" in caplog.text
