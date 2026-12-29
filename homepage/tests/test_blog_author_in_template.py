"""
Test that blog.author is available in post templates.
"""

from datetime import datetime
from unittest.mock import Mock

import pytest
from bs4 import BeautifulSoup
from cast.devdata import create_post, create_user
from cast.models import Blog, TemplateBaseDirectory
from django.db import connection
from django.template.loader import render_to_string
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from indieweb.models import Profile
from wagtail.models import Locale, Page, Site


class BlogAuthorTemplateTest(TestCase):
    def test_template_renders_blog_author(self):
        """Test that blog.author is rendered correctly in the template"""
        # Create mock objects
        mock_blog = Mock()
        mock_blog.author = "Jochen Wersdörfer"

        mock_page = Mock()
        mock_page.blog = mock_blog
        mock_page.owner = None  # No owner, so fallback is used
        mock_page.page_url = "/test-post/"
        mock_page.get_url_parts = lambda: (1, "https://blog.example", "/test-post/")
        mock_page.title = "Test Post"
        mock_page.visible_date = datetime(2025, 7, 25, 10, 0, 0)
        mock_page.body = []

        # Create context - now blog is passed directly in context
        context = {"page": mock_page, "blog": mock_blog, "render_detail": True, "comments_are_enabled": False}

        # Render the template
        html = render_to_string("cast/bootstrap5/post_body.html", context)

        # Check that the author is in the hidden h-card (fallback case without owner)
        self.assertIn("Jochen Wersdörfer", html)
        self.assertRegex(html, r'class="[^"]*\bh-entry\b[^"]*"')
        # Feeds show the post under another address, so the link has to be absolute
        self.assertIn('href="https://blog.example/jochen/"', html)
        # The h-card should be hidden
        self.assertIn('style="display: none;"', html)
        # Check for author info in the output
        self.assertIn("Jochen Wersdörfer", html)

    def test_template_with_none_author_shows_none(self):
        """Test that None author is included in the hidden h-card"""
        # Create mock objects with None author
        mock_blog = Mock()
        mock_blog.author = None

        mock_page = Mock()
        mock_page.blog = mock_blog
        mock_page.owner = None  # No owner, so fallback is used
        mock_page.page_url = "/test-post/"
        mock_page.get_url_parts = lambda: (1, "https://blog.example", "/test-post/")
        mock_page.title = "Test Post"
        mock_page.visible_date = datetime(2025, 7, 25, 10, 0, 0)
        mock_page.body = []

        # Create context - now blog is passed directly in context
        context = {"page": mock_page, "blog": mock_blog, "render_detail": True, "comments_are_enabled": False}

        # Render the template
        html = render_to_string("cast/bootstrap5/post_body.html", context)

        # This should show "None" in the hidden h-card
        self.assertIn("None", html)
        self.assertIn('style="display: none;"', html)

    def test_template_with_none_page_renders_nothing(self):
        """Test that template handles None page gracefully"""
        # Create context with None page
        context = {"page": None, "render_detail": False, "comments_are_enabled": False}

        # Render the template
        html = render_to_string("cast/bootstrap5/post_body.html", context)

        # Should render nothing or empty
        self.assertEqual(html.strip(), "")


@pytest.fixture
def blog(db):
    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    TemplateBaseDirectory.objects.create(site=site, name="bootstrap5")
    blog = Blog(title="Synthetic Blog", slug="synthetic-blog", owner=create_user(name="writer"), author="Blog Author")
    root.add_child(instance=blog)
    for number in range(3):
        create_post(blog=blog, num=number)
    return blog


def author_cards(client, url):
    response = client.get(url)
    assert response.status_code == 200
    return BeautifulSoup(response.content, "html.parser").select(".h-entry .p-author.h-card")


@pytest.mark.parametrize("path", ["", "test-post-1/"], ids=["list", "post"])
def test_author_card_shows_the_profile_of_the_owner(client, blog, path):
    """On real pages, where django-cast's ``owner`` is an unsaved user with nothing but the name."""
    Profile.objects.create(
        user=blog.owner,
        name="Profile Name",
        photo_url="https://example.com/photo.jpg",
        url="https://example.com/me/",
    )

    with CaptureQueriesContext(connection) as queries:
        cards = author_cards(client, blog.url + path)

    assert len(cards) == (1 if path else 3)
    for card in cards:
        assert card.select_one(".p-name").text == "Profile Name"
        assert card.select_one("a.u-url")["href"] == "https://example.com/me/"
        assert (card.select_one("img.u-photo")["src"], card.select_one("img.u-photo")["alt"]) == (
            "https://example.com/photo.jpg",
            "Profile Name",
        )
    assert sum('FROM "indieweb_profile"' in query["sql"] for query in queries) == 1


def test_author_card_leaves_out_what_the_profile_lacks(client, blog):
    Profile.objects.create(user=blog.owner)

    (card,) = author_cards(client, f"{blog.url}test-post-1/")

    assert card.select_one(".p-name").text == "writer"
    assert not card.select("img, a")


def test_author_card_names_the_blog_author_without_a_profile(client, blog):
    (card,) = author_cards(client, f"{blog.url}test-post-1/")

    assert card.select_one(".p-name").text == "Blog Author"
