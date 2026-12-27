"""Public pages run no inline script that the report-only policy would report (docs/csp.rst)."""

import base64
import hashlib

import pytest
from bs4 import BeautifulSoup
from cast.models import Post
from django.urls import reverse

from homepage.portfolio.tests.test_homepage_parity import make_portfolio_tree
from homepage.tests.test_newsletter import blogs, enable_newsletter  # noqa: F401


def policy_directives(header):
    return dict(part.strip().split(" ", 1) for part in header.split(";") if part.strip())


def blocked_inline_scripts(response):
    """Inline scripts of the page that its own report-only policy would report."""
    allowed = policy_directives(response.headers["Content-Security-Policy-Report-Only"])["script-src"].split()
    blocked = []
    for script in BeautifulSoup(response.content, "html.parser").find_all("script", src=False):
        digest = base64.b64encode(hashlib.sha256(script.string.encode()).digest()).decode()
        if (
            script.get("type") not in {"application/json", "application/ld+json"}
            and f"'sha256-{digest}'" not in allowed
        ):
            blocked.append(script.string)
    return blocked


def test_public_pages_have_no_inline_script_the_policy_reports(client, blogs, django_user_model):  # noqa: F811
    site, blog, _second = blogs
    enable_newsletter(site)
    for username in ("jochen", "katharina"):
        django_user_model.objects.create_user(username)
    post = blog.add_child(instance=Post(title="Synthetic post", slug="post", owner=blog.owner))
    paths = [reverse(name) for name in ("home", "jochen", "katharina", "account_login")]
    subscribe = reverse("cast:newsletter-subscribe", kwargs={"slug": blog.slug})

    for path in [*paths, blog.url, f"{blog.url}?search=post", post.url, f"{blog.url}feed/", subscribe]:
        response = client.get(path)
        assert response.status_code == 200, path
        assert blocked_inline_scripts(response) == [], path


@pytest.mark.django_db
def test_portfolio_has_no_inline_script_the_policy_reports(client):
    response = client.get(make_portfolio_tree().url)

    assert response.status_code == 200
    assert b"portfolio-theme" in response.content
    assert blocked_inline_scripts(response) == []


@pytest.mark.django_db
def test_post_share_links_carry_their_texts(client, blogs):  # noqa: F811
    _site, blog, _second = blogs
    post = blog.add_child(instance=Post(title="Synthetic post", slug="post", owner=blog.owner))

    page = BeautifulSoup(client.get(post.url).content, "html.parser")

    assert page.select_one("[data-cast-share-fediverse]")["data-label-instance"].startswith("Enter your Mastodon")
    assert page.select_one("[data-cast-copy-link]")["data-label-copied"] == "Link copied"
