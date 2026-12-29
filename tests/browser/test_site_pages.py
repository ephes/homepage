"""Pages of the main site in Chromium: readable in both color modes, nothing beyond a phone's screen."""

import mimetypes
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from allauth.account.models import EmailAddress
from cast.devdata import create_post, create_user
from cast.models import Blog, TemplateBaseDirectory
from django.contrib.staticfiles import finders
from django.urls import reverse
from indieweb.models import Profile, Webmention
from playwright.sync_api import sync_playwright
from wagtail.models import Locale, Page, Site

# Lowest contrast of the visible text in an element, with the background it stands on.
CONTRAST = """element => {
  const context = Object.assign(document.createElement('canvas'), {width: 1, height: 1}).getContext('2d');
  const rgba = color => {
    context.clearRect(0, 0, 1, 1); context.fillStyle = color; context.fillRect(0, 0, 1, 1);
    return context.getImageData(0, 0, 1, 1).data;
  };
  const luminance = color => [...color].slice(0, 3)
    .map(v => v / 255).map(v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
    .reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
  const background = node => {
    for (; node; node = node.parentElement) {
      const color = rgba(getComputedStyle(node).backgroundColor);
      if (color[3] === 255) return color;
    }
    return [255, 255, 255];
  };
  const [dark, light] = [rgba(getComputedStyle(element).color), background(element)]
    .map(luminance).sort((a, b) => a - b);
  return (light + .05) / (dark + .05);
}"""


@pytest.fixture
def owner(db):
    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    TemplateBaseDirectory.objects.create(site=site, name="bootstrap5")
    owner = create_user(name="jochen")
    owner.is_superuser = owner.is_staff = True
    owner.save()
    EmailAddress.objects.create(user=owner, email="writer@example.invalid", primary=True, verified=True)
    root.add_child(instance=Blog(title="Synthetic Blog", slug="synthetic-blog", owner=owner))
    return owner


@pytest.fixture
def show(owner):
    """Show rendered HTML in a phone's window; only the site's own static files are answered.

    The browser starts with the first page: while it runs, Django refuses database queries.
    """
    with ExitStack() as stack:

        def show(html, color_scheme="light"):
            browser = stack.enter_context(sync_playwright()).chromium.launch()
            stack.callback(browser.close)
            page = browser.new_page(
                viewport={"width": 390, "height": 844},
                color_scheme=color_scheme,
                has_touch=True,
                is_mobile=True,
                reduced_motion="reduce",
            )

            page.set_default_timeout(5000)

            def serve(route):
                url = urlsplit(route.request.url)
                if url.netloc != "testserver":
                    route.abort()
                elif url.path == "/page":
                    route.fulfill(body=html, content_type="text/html")
                elif filename := finders.find(unquote(url.path.removeprefix("/static/")).lstrip("/")):
                    route.fulfill(body=Path(filename).read_bytes(), content_type=mimetypes.guess_type(filename)[0])
                else:
                    route.fulfill(status=404)

            page.route("**/*", serve)
            page.goto("http://testserver/page")
            page.add_style_tag(content="* { transition: none !important; }")
            page.evaluate("scheme => document.documentElement.dataset.bsTheme = scheme", color_scheme)
            return page

        yield show


@pytest.mark.parametrize("color_scheme", ["light", "dark"])
def test_button_of_the_login_is_readable(client, show, color_scheme):
    page = show(client.get(reverse("account_login")).content, color_scheme)

    assert page.locator("main .btn-primary").evaluate(CONTRAST) >= 4.5


@pytest.mark.parametrize("color_scheme", ["light", "dark"])
def test_micropub_form_is_readable(client, owner, show, color_scheme):
    client.force_login(owner)
    page = show(client.get(reverse("micropub-form")).content, color_scheme)
    page.get_by_label("Article (with title)").check()
    page.locator("#id_content").focus()

    texts = page.locator(
        ":is(.card-title, .micropub-form label, .card-body h6, .badge, #id_content, .btn-primary):visible"
    ).all()
    assert len(texts) > 10
    unreadable = {
        text.text_content().strip(): contrast for text in texts if (contrast := text.evaluate(CONTRAST)) < 4.5
    }
    assert not unreadable


def test_long_heading_of_an_account_page_fits_a_phone(client, owner, show):
    client.force_login(owner)
    page = show(client.get(reverse("account_email")).content)

    assert page.evaluate("document.documentElement.scrollWidth") <= 390


@pytest.mark.parametrize("theme", ["bootstrap4", "bootstrap5", "react", "svelte", "webcomponents"])
@pytest.mark.parametrize("width", [390, 320])
def test_consent_page_of_indieauth_fits_a_phone(client, owner, show, theme, width):
    Profile.objects.create(user=owner, url="https://wersdoerfer.de/jochen/")
    TemplateBaseDirectory.objects.update(name=theme)
    client.force_login(owner)
    params = {
        "client_id": "https://a-long-name-of-an-application.example.invalid/",
        "redirect_uri": "https://a-long-name-of-an-application.example.invalid/callback",
        "state": "synthetic-state",
        "me": "https://wersdoerfer.de/jochen/",
        "scope": "create",
    }
    page = show(client.get(reverse("indieweb:auth"), params).content)
    page.set_viewport_size({"width": width, "height": 844})

    assert page.get_by_role("button", name="Approve").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_webmention_of_an_author_with_a_long_name_fits_a_phone(client, owner, show):
    post = create_post(blog=Blog.objects.get(slug="synthetic-blog"))
    Webmention.objects.create(
        source_url="https://source.example.invalid/1",
        target_url=post.full_url,
        status="verified",
        mention_type="reply",
        author_name="W" * 60,  # capitals, which the theme cannot hyphenate
        author_url="https://source.example.invalid/",
        content="Thanks!",
    )
    client.post(reverse("cast:select-theme"), {"template_base_dir": "webcomponents", "next": "/"})
    response = client.get(post.url)
    assert "cast/webcomponents/post.html" in [template.name for template in response.templates]
    page = show(response.content)

    assert page.locator(".webmentions-container").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_mail_address_of_the_profile_has_the_icon_of_a_letter(client, show):
    page = show(client.get(reverse("jochen")).content)

    icon = "element => getComputedStyle(element, '::before').content"
    assert "✉️" in page.locator("main li a[href^='mailto:']").evaluate(icon)
    assert "🐘" in page.locator("main li a", has_text="Mastodon").evaluate(icon)
