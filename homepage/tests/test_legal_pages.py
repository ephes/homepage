"""Imprint and privacy policy of the main site and their footer links (docs/legal.rst)."""

import json
import os
import subprocess
import sys

import pytest
from bs4 import BeautifulSoup
from cast.models import TemplateBaseDirectory
from django.template.loader import render_to_string

from .test_canonical_and_sitemap import PORTFOLIO_HOST, blog, home, owner, portfolio  # noqa: F401
from .test_production_sentry import DUMMY_PRODUCTION_ENV, REPO_ROOT

pytestmark = pytest.mark.django_db

LEGAL_PATHS = ["/impressum/", "/datenschutz/"]


@pytest.fixture
def legal_pages_on(settings):
    settings.HOMEPAGE_LEGAL_PAGES = True


@pytest.fixture
def vite_dev_mode(monkeypatch, settings):
    """The test settings have no built manifest for these themes; dev mode needs none."""
    apps = {"cast": {"dev_mode": True}, "cast_vue": {"dev_mode": True}}
    settings.DJANGO_VITE = {**settings.DJANGO_VITE, **apps}
    monkeypatch.setattr("django_vite.core.asset_loader.DjangoViteAssetLoader._instance", None)


def soup_of(response, status=200):
    assert response.status_code == status
    return BeautifulSoup(response.content, "html.parser")


def legal_links(soup):
    """Targets of the legal links in the page's footers, in order."""
    return [link["href"] for link in soup.select("footer a") if link["href"] in LEGAL_PATHS]


@pytest.mark.parametrize("path", LEGAL_PATHS)
def test_pages_are_off_by_default(client, home, path):  # noqa: F811
    assert client.get(path).status_code == 404
    assert legal_links(soup_of(client.get("/"))) == []


@pytest.mark.parametrize("path", LEGAL_PATHS)
def test_pages_are_german_and_english_with_the_same_contact(client, home, legal_pages_on, path):  # noqa: F811
    soup = soup_of(client.get(path))

    german, english = soup.select("main article")
    assert (german["lang"], english["lang"]) == ("de", "en")
    assert english["id"] == "english"
    assert len(german.find_all("h2")) == len(english.find_all("h2"))
    for article, country in ((german, "Deutschland"), (english, "Germany")):
        assert list(article.address.stripped_strings) == [
            "Jochen Wersdörfer",
            "Augustastraße 6",
            "40477 Düsseldorf",
            country,
        ]
        mail_links = article.select('a[href^="mailto:"]')
        assert {(link["href"], link.get_text()) for link in mail_links} == {
            ("mailto:jochen-www@wersdoerfer.de", "jochen-www@wersdoerfer.de")
        }
        assert "Katharina Wersd" not in article.get_text()
    assert legal_links(soup) == LEGAL_PATHS


def test_privacy_policy_has_newsletter_anchors(client, home, legal_pages_on):  # noqa: F811
    soup = soup_of(client.get("/datenschutz/"))

    assert soup.select_one('article[lang="de"] h2#newsletter') is not None
    assert soup.select_one('article[lang="en"] h2#newsletter-en') is not None


@pytest.mark.parametrize("theme", ["bootstrap5", "bootstrap4", "plain", "react", "vue"])
@pytest.mark.parametrize("enabled", [True, False])
def test_footer_links_on_the_blog_list(client, blog, settings, vite_dev_mode, theme, enabled):  # noqa: F811
    settings.HOMEPAGE_LEGAL_PAGES = enabled
    TemplateBaseDirectory.objects.update(name=theme)

    response = client.get("/blogs/synthetic_blog/")

    assert f"cast/{theme}/base.html" in [template.name for template in response.templates]
    assert legal_links(soup_of(response)) == (LEGAL_PATHS if enabled else [])


@pytest.mark.parametrize("template", ["cast/vue/404.html", "cast/vue/spa.html", "cast/react/page.html"])
def test_footer_links_in_vue_and_static_react_pages(template, vite_dev_mode):
    with_links = BeautifulSoup(render_to_string(template, {"show_legal_links": True}), "html.parser")
    without_links = BeautifulSoup(render_to_string(template, {}), "html.parser")

    assert legal_links(with_links) == LEGAL_PATHS
    assert legal_links(without_links) == []


def test_not_found_page_keeps_the_footer_links(client, home, legal_pages_on):  # noqa: F811
    assert legal_links(soup_of(client.get("/gibt-es-nicht/"), status=404)) == LEGAL_PATHS


@pytest.mark.parametrize("path", ["/", *LEGAL_PATHS])
def test_portfolio_host_is_unchanged(client, portfolio, settings, path):  # noqa: F811
    settings.HOMEPAGE_LEGAL_PAGES = False
    before = client.get(path, HTTP_HOST=PORTFOLIO_HOST)
    settings.HOMEPAGE_LEGAL_PAGES = True
    after = client.get(path, HTTP_HOST=PORTFOLIO_HOST)

    assert before.status_code == after.status_code == 200
    assert before.content == after.content
    assert "portfolio-site" in after.content.decode()


@pytest.mark.parametrize("path", LEGAL_PATHS)
def test_portfolio_host_without_its_own_site_stays_404(client, home, legal_pages_on, path):  # noqa: F811
    """Staging: the copied database names the production portfolio host, so the default site answers."""
    assert client.get(path, HTTP_HOST=PORTFOLIO_HOST).status_code == 404


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_production_settings_switch_the_pages_on(tmp_path, environment):
    probe = "import json; from django.conf import settings; print(json.dumps(settings.HOMEPAGE_LEGAL_PAGES))"
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env |= DUMMY_PRODUCTION_ENV | {
        "DJANGO_CACHE_LOCATION": str(tmp_path),
        "DJANGO_SENTRY_ENVIRONMENT": environment,
    }
    result = subprocess.run(
        [sys.executable, "-c", probe], cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1]) is True
