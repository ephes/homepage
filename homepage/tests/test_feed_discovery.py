"""Feed autodiscovery links of the blogs, the home page and /jochen/ (docs/seo.rst).

The fixtures of ``test_canonical_and_sitemap`` mirror production: the main site
serves the blogs below ``/blogs/``, the portfolio has its own site and URLconf
on ``PORTFOLIO_HOST``.
"""

import pytest
from bs4 import BeautifulSoup
from cast.models import Blog
from django.contrib.auth import get_user_model
from django.template import Context, Template
from django.test import RequestFactory
from django.urls import reverse
from wagtail.models import PageViewRestriction

from homepage.portfolio.tests.test_pages import add_project

from .test_canonical_and_sitemap import PORTFOLIO_HOST, add_post, blog, home, owner, portfolio  # noqa: F401

pytestmark = pytest.mark.django_db

FEEDS = [
    ("application/rss+xml", "/blogs/synthetic_blog/feed/rss.xml"),
    ("application/atom+xml", "/blogs/synthetic_blog/feed/atom.xml"),
]


def alternates(response):
    assert response.status_code == 200
    head = BeautifulSoup(response.content, "html.parser").head
    return [(tag["type"], tag["href"]) for tag in head.select('link[rel~="alternate"]')]


def test_blog_list_and_post_name_both_feeds(client, blog, owner):  # noqa: F811
    add_post(blog, owner, "beitrag")

    assert alternates(client.get("/blogs/synthetic_blog/")) == FEEDS
    assert alternates(client.get("/blogs/synthetic_blog/beitrag/")) == FEEDS
    for _, href in FEEDS:
        assert client.get(href).status_code == 200


def test_blog_with_an_umlaut_in_its_address_names_its_feeds(client, blog, owner):  # noqa: F811
    blog.slug = "küche"
    blog.save()

    feeds = alternates(client.get("/blogs/küche/"))

    assert [href for _, href in feeds] == ["/blogs/k%C3%BCche/feed/rss.xml", "/blogs/k%C3%BCche/feed/atom.xml"]
    for _, href in feeds:
        assert client.get(href).status_code == 200


def test_restricted_blog_names_no_feed(client, blog, owner):  # noqa: F811
    add_post(blog, owner, "beitrag")
    PageViewRestriction.objects.create(page=blog, restriction_type=PageViewRestriction.LOGIN)
    client.force_login(owner)

    assert alternates(client.get("/blogs/synthetic_blog/")) == []
    assert alternates(client.get("/blogs/synthetic_blog/beitrag/")) == []
    # The feed itself refuses a restricted blog, so no link points to a 404.
    assert client.get(FEEDS[0][1]).status_code == 404


@pytest.fixture
def main_blog(home, owner):  # noqa: F811
    return home.add_child(instance=Blog(title="Main Blog", slug="ephes_blog", owner=owner))


MAIN_FEEDS = [
    ("application/rss+xml", "/blogs/ephes_blog/feed/rss.xml"),
    ("application/atom+xml", "/blogs/ephes_blog/feed/atom.xml"),
]


@pytest.mark.parametrize("url_name", ["home", "jochen"])
def test_home_and_profile_name_the_main_blog_feeds(client, main_blog, url_name):
    get_user_model().objects.create_user(username="jochen")

    assert alternates(client.get(reverse(url_name))) == MAIN_FEEDS


@pytest.mark.parametrize("url_name", ["home", "jochen"])
def test_home_and_profile_name_no_feed_without_the_main_blog(client, home, url_name):  # noqa: F811
    get_user_model().objects.create_user(username="jochen")

    assert alternates(client.get(reverse(url_name))) == []


def test_portfolio_host_names_no_blog_feed(client, blog, owner, portfolio, main_blog):  # noqa: F811
    project = add_project(portfolio)

    for path in ("/", f"/{project.slug}/"):
        assert alternates(client.get(path, HTTP_HOST=PORTFOLIO_HOST)) == []


def test_feed_links_name_only_blogs_of_the_request_site(blog, portfolio):  # noqa: F811
    """A blog of another Wagtail site (the main blog seen from the portfolio host) gets no links.

    The portfolio URLconf can reverse the feed routes (it appends the main
    routes for templates), but the feeds only answer on the blog's own site.
    """
    template = Template("{% load seo_tags %}{% blog_feed_links %}{% blog_feed_links 'synthetic_blog' %}")
    main = RequestFactory().get("/")
    other = RequestFactory().get("/", HTTP_HOST=PORTFOLIO_HOST)

    assert template.render(Context({"request": main, "blog": blog})).count('rel="alternate"') == 4
    assert template.render(Context({"request": other, "blog": blog})) == ""
