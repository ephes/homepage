"""``/blogs/`` is Wagtail's root page. On the main site it is an empty default page."""

import pytest
from wagtail.models import Locale, Page, Site

from homepage.portfolio.models import PortfolioIndexPage


@pytest.fixture
def home(db):
    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    home = root.add_child(instance=Page(title="Welcome to your new Wagtail site!", slug="blogs-root"))
    Site.objects.create(hostname="testserver", root_page=home, is_default_site=True)
    return home


@pytest.mark.parametrize("method", ["get", "head"])
def test_empty_root_page_leads_to_the_front_page(client, home, method):
    response = getattr(client, method)("/blogs/")

    assert (response.status_code, response["Location"]) == (302, "/")


def test_pages_below_the_root_page_are_still_served(client, home):
    home.add_child(instance=Page(title="A page below", slug="below"))

    response = client.get("/blogs/below/")

    assert response.status_code == 200
    assert b"A page below" in response.content


def test_root_page_with_content_is_served(client, home):
    index = home.add_child(instance=PortfolioIndexPage(title="My portfolio", slug="portfolio", hero_heading="Hello"))
    Site.objects.update(root_page=index)

    response = client.get("/blogs/")

    assert response.status_code == 200
    assert b"My portfolio" in response.content


def test_empty_root_page_of_a_portfolio_host_does_not_redirect_to_itself(client, home, settings):
    settings.PORTFOLIO_HOSTS = ["testserver"]

    assert client.get("/").status_code == 200
