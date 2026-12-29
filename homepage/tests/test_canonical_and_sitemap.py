"""Canonical links of the blog lists and the sitemaps of both hosts (docs/seo.rst).

The fixtures mirror production: the main site's root is a plain Wagtail page served
at ``/blogs/`` on the main host, the portfolio is a sibling tree with its own site
on a portfolio host (``PORTFOLIO_HOSTS``), and both sites run on port 443.
"""

import xml.etree.ElementTree as ET

import pytest
from bs4 import BeautifulSoup
from cast.devdata import create_user
from cast.models import Blog, HomePage, Post, TemplateBaseDirectory
from django.core.management import call_command
from wagtail.models import Locale, Page, PageViewRestriction, Site

from homepage.portfolio.models import PortfolioIndexPage
from homepage.portfolio.tests.test_pages import add_project

pytestmark = pytest.mark.django_db

SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
PORTFOLIO_HOST = "design.example.test"


@pytest.fixture
def home(settings):
    settings.PORTFOLIO_HOSTS = [PORTFOLIO_HOST]
    settings.ALLOWED_HOSTS = ["testserver", PORTFOLIO_HOST]
    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    home = root.add_child(instance=Page(title="Welcome", slug="home"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", port=443, root_page=home, is_default_site=True)
    TemplateBaseDirectory.objects.create(site=site, name="bootstrap5")
    return home


@pytest.fixture
def owner(db):
    return create_user(name="seo-owner")


@pytest.fixture
def blog(home, owner):
    return home.add_child(instance=Blog(title="Synthetic Blog", slug="synthetic_blog", owner=owner))


@pytest.fixture
def portfolio(home):
    call_command("seed_portfolio", create=True, hostname=PORTFOLIO_HOST)
    index = PortfolioIndexPage.objects.get()
    index.save_revision().publish()
    return index


def add_post(parent, owner, slug, tags=(), **fields):
    post = parent.add_child(instance=Post(title=slug.title(), slug=slug, owner=owner, **fields))
    post.tags.add(*tags)
    if post.live:
        post.save_revision().publish()
    return post


def canonicals(response):
    assert response.status_code == 200
    head = BeautifulSoup(response.content, "html.parser").head
    return [tag["href"] for tag in head.select('link[rel~="canonical"]')]


LIST = "https://testserver/blogs/synthetic_blog/"


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ({}, LIST),
        ({"page": "1"}, LIST),
        ({"page": "2"}, f"{LIST}?page=2"),
        ({"page": "3", "utm_source": "test"}, f"{LIST}?page=3"),
        ({"page": "last"}, f"{LIST}?page=3"),
        ({"page": "2", "gclid": "x", "utm_medium": "mail"}, f"{LIST}?page=2"),
        ({"page": "2", "tag_facets": "python"}, LIST),
        ({"page": "2", "date_after": "", "category_facets": ""}, LIST),
        ({"page": "2", "search": "Beitrag"}, LIST),
        ({"page": "2", "o": "-visible_date"}, LIST),
    ],
)
def test_list_follow_up_pages_are_their_own_canonical(client, blog, owner, query, expected):
    for num in range(12):  # three pages of five posts
        add_post(blog, owner, f"beitrag-{num}", tags=["python"])

    assert canonicals(client.get("/blogs/synthetic_blog/", query)) == [expected]


def test_follow_up_pages_are_their_own_canonical_in_the_web_components_theme(client, blog, owner):
    blog.template_base_dir = "webcomponents"
    blog.save()
    for num in range(6):
        add_post(blog, owner, f"beitrag-{num}")

    assert canonicals(client.get("/blogs/synthetic_blog/", {"page": "2"})) == [f"{LIST}?page=2"]


def test_post_canonical_is_unchanged(client, blog, owner):
    add_post(blog, owner, "beitrag")

    assert canonicals(client.get("/blogs/synthetic_blog/beitrag/", {"page": "2"})) == [f"{LIST}beitrag/"]


def sitemap_locations(client, **headers):
    response = client.get("/sitemap.xml", **headers)
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/xml")
    return {loc.text for loc in ET.fromstring(response.content).findall("sm:url/sm:loc", SITEMAP_NS)}


def test_main_sitemap_lists_only_indexable_live_pages(client, home, blog, owner, portfolio):
    add_post(blog, owner, "beitrag")
    add_post(blog, owner, "entwurf", live=False)
    private = add_post(blog, owner, "privat")
    PageViewRestriction.objects.create(page=private, restriction_type=PageViewRestriction.PASSWORD, password="x")
    family = home.add_child(instance=Blog(title="Family", slug="family_blog", owner=owner, noindex=True))
    add_post(family, owner, "familie")
    # A sibling whose slug starts like the noindex blog stays listed.
    home.add_child(instance=Blog(title="Family 2", slug="family_blog_2", owner=owner))
    # Unicode slugs are percent-encoded in the sitemap and still served by Wagtail.
    add_post(blog, owner, "über-python")
    # django-cast serves /blogs/select-theme/ itself, so a page there is never reached.
    home.add_child(instance=Blog(title="Shadowed", slug="select-theme", owner=owner))
    # A home page alias only redirects to its target; a home page without alias stays listed.
    home.add_child(instance=HomePage(title="Alias", slug="alias", alias_for_page=blog))
    home.add_child(instance=HomePage(title="Start", slug="start"))
    add_project(portfolio)

    # /blogs/ is the plain Wagtail root page, a placeholder without a template.
    assert sitemap_locations(client) == {
        LIST,
        f"{LIST}beitrag/",
        f"{LIST}%C3%BCber-python/",
        "https://testserver/blogs/family_blog_2/",
        "https://testserver/blogs/start/",
    }


@pytest.mark.parametrize("request_host", [PORTFOLIO_HOST, f"{PORTFOLIO_HOST}:8000"])
def test_portfolio_sitemap_lists_the_portfolio_pages_on_its_host(client, blog, owner, portfolio, request_host):
    add_post(blog, owner, "beitrag")
    project = add_project(portfolio)
    add_project(portfolio, title="Entwurf", publish=False)

    assert sitemap_locations(client, HTTP_HOST=request_host) == {
        f"https://{PORTFOLIO_HOST}/",
        f"https://{PORTFOLIO_HOST}/{project.slug}/",
    }


@pytest.mark.parametrize(
    ("request_host", "expected"),
    [
        ("testserver", "https://testserver/sitemap.xml"),
        ("alias.example.test", "https://testserver/sitemap.xml"),
        (PORTFOLIO_HOST, f"https://{PORTFOLIO_HOST}/sitemap.xml"),
    ],
)
def test_robots_txt_names_the_sitemap_of_the_same_site(client, settings, portfolio, request_host, expected):
    settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, "alias.example.test"]

    response = client.get("/robots.txt", HTTP_HOST=request_host)

    assert response.status_code == 200
    assert response.content.decode().endswith(f"\n\nSitemap: {expected}\n")


def test_robots_txt_names_no_sitemap_without_a_wagtail_site(client):
    Site.objects.all().delete()

    content = client.get("/robots.txt").content.decode()

    assert "Sitemap:" not in content
    assert content.endswith("Disallow: /*?*&category_facets=\n")
    assert client.get("/sitemap.xml").status_code == 404
