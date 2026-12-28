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
TITLES = {
    "/impressum/": {"de": "Impressum", "en": "Imprint"},
    "/datenschutz/": {"de": "Datenschutz", "en": "Privacy"},
}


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


@pytest.mark.parametrize(
    "accept_language, language",
    [
        ("de", "de"),
        ("de-DE,de;q=0.9,en;q=0.8", "de"),
        ("de-AT", "de"),
        ("en-US,en;q=0.9,de;q=0.8", "en"),
        ("en;q=0.5,de;q=0.9", "de"),
        ("fr", "en"),
        ("*", "en"),
        (None, "en"),
    ],
)
@pytest.mark.parametrize("path", LEGAL_PATHS)
def test_pages_are_in_the_language_of_the_browser(
    client, home, legal_pages_on, path, accept_language, language  # noqa: F811
):
    headers = {"accept-language": accept_language} if accept_language else {}
    response = client.get(path, headers=headers)
    soup = soup_of(response)

    (article,) = soup.select("main article")
    assert (soup.html["lang"], article["lang"]) == (language, language)
    assert (soup.title.get_text(), article.h1.get_text()) == (TITLES[path][language],) * 2
    assert "accept-language" in response["Vary"].lower()
    # Neither a switch nor a link to the other language.
    assert soup.select("[hreflang], main a[href^='#']") == []
    assert legal_links(soup) == LEGAL_PATHS


@pytest.mark.parametrize("language, country", [("de", "Deutschland"), ("en", "Germany")])
@pytest.mark.parametrize("path", LEGAL_PATHS)
def test_pages_have_the_same_contact_in_both_languages(
    client, home, legal_pages_on, path, language, country  # noqa: F811
):
    article = soup_of(client.get(path, headers={"accept-language": language})).select_one("main article")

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


@pytest.mark.parametrize("path", LEGAL_PATHS)
def test_both_languages_have_the_same_sections(client, home, legal_pages_on, path):  # noqa: F811
    german, english = (soup_of(client.get(path, headers={"accept-language": lang})) for lang in ("de", "en"))

    assert len(german.select("main h2")) == len(english.select("main h2")) > 3


@pytest.mark.parametrize(
    "language, heading", [("de", "Wer hinter dieser Seite steckt"), ("en", "Who is behind this site")]
)
def test_imprint_does_not_refer_to_the_ddg(client, home, legal_pages_on, language, heading):  # noqa: F811
    article = soup_of(client.get("/impressum/", headers={"accept-language": language})).select_one("main article")

    assert article.h2.get_text() == heading
    assert "DDG" not in article.get_text()
    assert "MStV" in article.get_text()


@pytest.mark.parametrize("language", ["de", "en"])
def test_privacy_policy_has_newsletter_anchors(client, home, legal_pages_on, language):  # noqa: F811
    soup = soup_of(client.get("/datenschutz/", headers={"accept-language": language}))

    assert soup.select_one("h2#newsletter").get_text() == "Newsletter"
    # Older mails and the newsletter settings may link to this one.
    assert soup.select_one("h2#newsletter #newsletter-en") is not None


def test_other_pages_ignore_the_browser_language(client, blog, legal_pages_on):  # noqa: F811
    client.get("/impressum/", headers={"accept-language": "de"})
    response = client.get("/blogs/synthetic_blog/", headers={"accept-language": "de"})

    assert soup_of(response).html["lang"] == "en-us"
    assert "accept-language" not in response.get("Vary", "").lower()


@pytest.mark.parametrize("theme", ["bootstrap5", "bootstrap4", "plain", "react", "svelte", "vue", "webcomponents"])
@pytest.mark.parametrize("enabled", [True, False])
def test_footer_links_on_the_blog_list(client, blog, settings, vite_dev_mode, theme, enabled):  # noqa: F811
    settings.HOMEPAGE_LEGAL_PAGES = enabled
    TemplateBaseDirectory.objects.update(name=theme)

    response = client.get("/blogs/synthetic_blog/")

    assert f"cast/{theme}/base.html" in [template.name for template in response.templates]
    assert legal_links(soup_of(response)) == (LEGAL_PATHS if enabled else [])


@pytest.mark.parametrize(
    "template", ["cast/vue/404.html", "cast/vue/base.html", "cast/react/page.html", "cast/svelte/404.html"]
)
def test_footer_links_in_pages_without_a_blog(template, vite_dev_mode):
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
