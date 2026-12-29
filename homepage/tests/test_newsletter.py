"""The weeknotes newsletter: signup forms, links, wording and mail (docs/newsletter.rst).

The signup form sits below the post list of the weeknotes blog and below its weeknotes,
the start page and the footers link to the signup page, all of it only while the
newsletter is enabled in the site settings. Confirmation mails run on the
``cast_transcripts`` database worker; the tests run that worker once in batch mode
and capture the mail in Django's test outbox. All addresses are synthetic.
"""

import json
import re
from datetime import timedelta
from html.parser import HTMLParser

import pytest
from bs4 import BeautifulSoup
from cast.devdata import create_user
from cast.models import Blog, NewsletterSettings, NewsletterSubscriber, Post, TemplateBaseDirectory
from cast.newsletter.mail import build_issue_mailing, newsletter_site_for
from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from django_vite.core.asset_loader import DjangoViteAssetLoader
from wagtail.models import Locale, Page, PageViewRestriction, Site

from homepage.core.newsletter import drop_newsletter_transactions, scrub_newsletter_tokens

READER = "reader@example.org"
SENDER = "Synthetic Blog <newsletter@example.org>"
ANALYTICS = "plausible.io/js/script.js"
SUBSCRIBE_URL = "/blogs/newsletter/subscribe/ephes_blog/"
FORM_THEMES = ["bootstrap5", "bootstrap4", "plain"]


class _Forms(HTMLParser):
    """Collect the action of every newsletter form on a page."""

    def __init__(self):
        super().__init__()
        self.actions = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "form" and "cast-newsletter-form" in (attributes.get("class") or "").split():
            self.actions.append(attributes.get("action"))


def newsletter_form_actions(response):
    parser = _Forms()
    parser.feed(response.content.decode())
    return parser.actions


@pytest.fixture(autouse=True)
def _clear_signup_limit():
    # The signup limit counts per client address in the default cache.
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def blogs(db):
    """The weeknotes blog and another synthetic blog on a Bootstrap 5 site."""
    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    TemplateBaseDirectory.objects.create(site=site, name="bootstrap5")
    owner = create_user(name="newsletter-owner")
    first = Blog(title="First Synthetic Blog", slug="ephes_blog", owner=owner)
    second = Blog(title="Second Synthetic Blog", slug="second-synthetic-blog", owner=owner)
    root.add_child(instance=first)
    root.add_child(instance=second)
    return site, first, second


def add_post(blog, slug, *, days_ago=0, **fields):
    visible_date = timezone.now() - timedelta(days=days_ago)
    post = Post(title=f"Synthetic {slug}", slug=slug, owner=blog.owner, visible_date=visible_date, **fields)
    blog.add_child(instance=post)
    return post


def signup_links(response, selector):
    """Targets of the links to the signup page inside ``selector``."""
    soup = BeautifulSoup(response.content, "html.parser")
    return [link["href"] for link in soup.select(f"{selector} a[href]") if "/newsletter/subscribe/" in link["href"]]


def enable_newsletter(site, **fields):
    newsletter_settings = NewsletterSettings.for_site(site)
    newsletter_settings.enabled = True
    newsletter_settings.from_email = SENDER
    for name, value in fields.items():
        setattr(newsletter_settings, name, value)
    newsletter_settings.save()
    return newsletter_settings


@pytest.fixture
def run_worker(monkeypatch):
    """Run the ``cast_transcripts`` database worker until its queue is empty."""
    # Between tasks the worker closes old connections; inside the test transaction
    # that would close the test's own connection.
    monkeypatch.setattr("django_tasks_db.management.commands.db_worker.close_old_connections", lambda: None)

    def run():
        call_command("db_worker", "--backend", "cast_transcripts", "--batch", "--no-startup-delay")

    return run


def test_newsletter_and_rendition_tasks_use_the_database_worker():
    assert settings.CAST_NEWSLETTER_TASK_BACKEND == "cast_transcripts"
    assert settings.CAST_RENDITION_TASK_BACKEND == "cast_transcripts"
    assert settings.TASKS["cast_transcripts"]["BACKEND"] == "django_tasks_db.DatabaseBackend"


def test_disabled_newsletter_adds_nothing_to_the_blog_overview(client, blogs):
    site, first, _second = blogs

    response = client.get(first.url)

    assert response.status_code == 200
    content = response.content.decode()
    assert newsletter_form_actions(response) == []
    assert "site-newsletter" not in content
    assert ANALYTICS in content
    subscribe_url = reverse("cast:newsletter-subscribe", kwargs={"slug": first.slug})
    assert client.get(subscribe_url).status_code == 404


@pytest.fixture
def vite_dev_mode(monkeypatch, settings):
    """The test settings have no built manifest for these themes; dev mode needs none."""
    settings.DJANGO_VITE = {**settings.DJANGO_VITE, "cast": {"dev_mode": True}, "cast_vue": {"dev_mode": True}}
    monkeypatch.setattr("django_vite.core.asset_loader.DjangoViteAssetLoader._instance", None)


@pytest.fixture
def without_bundles(monkeypatch):
    """The feed pages need the bundles of all themes, which the test settings do not know."""
    for name in ("generate_vite_asset", "generate_vite_asset_url", "generate_vite_ws_client"):
        monkeypatch.setattr(DjangoViteAssetLoader, name, lambda *args, **kwargs: "")


@pytest.mark.parametrize("theme", FORM_THEMES)
def test_form_is_on_the_weeknotes_blog_and_below_weeknotes_only(client, blogs, vite_dev_mode, theme):
    site, first, second = blogs
    enable_newsletter(site, privacy_url="https://example.org/privacy/")
    TemplateBaseDirectory.objects.filter(site=site).update(name=theme)
    weeknotes = add_post(first, "weeknotes-2026-12-21")
    article = add_post(first, "an-article")
    elsewhere = add_post(second, "weeknotes-2026-12-14")

    for page in (first, weeknotes):
        response = client.get(page.url)
        assert f"cast/{theme}/base.html" in [template.name for template in response.templates]
        assert newsletter_form_actions(response) == [SUBSCRIBE_URL]
        content = response.content.decode()
        assert "Weeknotes by email, about once a week" in content
        assert 'href="https://example.org/privacy/"' in content
    for page in (article, second, elsewhere):
        response = client.get(page.url)
        assert response.status_code == 200
        assert newsletter_form_actions(response) == []


@pytest.mark.parametrize("theme", [*FORM_THEMES, "webcomponents", "vue", "react", "svelte"])
def test_footer_links_to_the_signup_page_only_while_enabled(client, blogs, vite_dev_mode, theme):
    site, first, second = blogs
    TemplateBaseDirectory.objects.filter(site=site).update(name=theme)
    pages = [first, second, add_post(first, "weeknotes-2026-12-21"), add_post(first, "an-article")]

    for page in pages:
        response = client.get(page.url)
        assert f"cast/{theme}/base.html" in [template.name for template in response.templates]
        assert signup_links(response, "body") == []
    enable_newsletter(site)
    for page in pages:
        assert signup_links(client.get(page.url), "footer") == [SUBSCRIBE_URL]


def test_start_page_links_to_the_signup_page_only_while_enabled(client, blogs):
    site, _first, _second = blogs

    assert signup_links(client.get("/"), "body") == []
    enable_newsletter(site)
    response = client.get("/")
    assert signup_links(response, ".quick-links") == [SUBSCRIBE_URL]
    assert signup_links(response, "footer") == [SUBSCRIBE_URL]


def test_no_signup_links_without_a_public_weeknotes_blog(client, blogs):
    site, first, _second = blogs
    enable_newsletter(site)
    restriction = PageViewRestriction.objects.create(page=first, restriction_type=PageViewRestriction.LOGIN)

    assert signup_links(client.get("/"), "body") == []
    restriction.delete()
    first.unpublish()
    assert signup_links(client.get("/"), "body") == []


def test_portfolio_host_has_no_signup_link(client, blogs, settings):
    """A portfolio host without a site of its own gets the default site, where the newsletter is on."""
    site, _first, _second = blogs
    enable_newsletter(site)
    settings.PORTFOLIO_HOSTS = ["design.example.org"]
    settings.ALLOWED_HOSTS = ["testserver", "design.example.org"]

    response = client.get("/gibt-es-nicht/", HTTP_HOST="design.example.org")

    assert response.status_code == 404
    assert signup_links(response, "body") == []
    assert signup_links(client.get("/gibt-es-nicht/"), "footer") == [SUBSCRIBE_URL]


@pytest.mark.parametrize("theme", [*FORM_THEMES, "webcomponents", "vue", "react", "svelte"])
def test_signup_page_links_the_newest_public_weeknotes(client, blogs, vite_dev_mode, theme):
    site, first, second = blogs
    enable_newsletter(site)
    TemplateBaseDirectory.objects.filter(site=site).update(name=theme)
    assert "latest issue" not in client.get(SUBSCRIBE_URL).content.decode()

    add_post(first, "weeknotes-2026-12-07", days_ago=14)
    newest = add_post(first, "weeknotes-2026-12-14", days_ago=7)
    add_post(first, "an-article")
    add_post(second, "weeknotes-elsewhere")
    add_post(first, "weeknotes-draft", live=False)
    restricted = add_post(first, "weeknotes-restricted")
    PageViewRestriction.objects.create(page=restricted, restriction_type=PageViewRestriction.LOGIN)

    response = client.get(SUBSCRIBE_URL)

    assert f"cast/{theme}/newsletter/base.html" in [template.name for template in response.templates]
    assert newsletter_form_actions(response) == [SUBSCRIBE_URL]
    soup = BeautifulSoup(response.content, "html.parser")
    links = [link["href"] for link in soup.select(".cast-newsletter a[href]")]
    assert links == [newest.url]


@pytest.mark.parametrize("theme", ["bootstrap5", "webcomponents", "vue", "react", "svelte"])
def test_feed_page_takes_signups_for_the_weeknotes_only(client, blogs, without_bundles, theme):
    """The themes put django-cast's form on the feed page of every blog; its text promises the weeknotes."""
    site, first, second = blogs
    enable_newsletter(site)
    TemplateBaseDirectory.objects.filter(site=site).update(name=theme)

    def feed_page(blog):
        response = client.get(reverse("cast:feed_detail", kwargs={"slug": blog.slug}))
        assert f"cast/{theme}/feed_detail.html" in [template.name for template in response.templates]
        return response

    assert newsletter_form_actions(feed_page(first)) == [SUBSCRIBE_URL]
    elsewhere = feed_page(second)
    assert newsletter_form_actions(elsewhere) == []
    assert signup_links(elsewhere, ".cast-newsletter-elsewhere") == [SUBSCRIBE_URL]

    first.unpublish()
    elsewhere = feed_page(second)
    assert newsletter_form_actions(elsewhere) == []
    assert signup_links(elsewhere, ".cast-newsletter-elsewhere") == []


def test_react_theme_links_to_the_weeknotes_from_every_blog(client, blogs, without_bundles):
    site, first, second = blogs
    TemplateBaseDirectory.objects.filter(site=site).update(name="react")
    pages = [first, second, add_post(first, "an-article"), add_post(second, "elsewhere")]

    assert [signup_links(client.get(page.url), "main") for page in pages] == [[]] * 4
    enable_newsletter(site)
    for page in pages:
        response = client.get(page.url)
        assert signup_links(response, ".cr-say") == [SUBSCRIBE_URL]
        assert set(signup_links(response, "body")) == {SUBSCRIBE_URL}


def test_signup_page_of_another_blog_leads_to_the_weeknotes(client, blogs):
    site, first, second = blogs
    enable_newsletter(site)
    subscribe_url = reverse("cast:newsletter-subscribe", kwargs={"slug": second.slug})

    for response in (client.get(subscribe_url), client.post(subscribe_url, {"email": READER, "topic": ""})):
        assert response.status_code == 302
        assert response["Location"] == SUBSCRIBE_URL

    first.unpublish()
    for response in (client.get(subscribe_url), client.post(subscribe_url, {"email": READER, "topic": ""})):
        assert response.status_code == 404
    assert not NewsletterSubscriber.objects.exists()


@pytest.mark.parametrize("status", ["pending", "confirmed"])
def test_confirmation_link_of_another_blog_leads_to_the_weeknotes(client, blogs, status):
    site, first, second = blogs
    enable_newsletter(site)
    subscriber = NewsletterSubscriber.objects.create(blog=second, email=READER, status=status)
    confirm_url = reverse("cast:newsletter-confirm", kwargs={"token": subscriber.token})

    for response in (client.get(confirm_url), client.post(confirm_url), client.post(confirm_url, {"reason": "x"})):
        assert response.status_code == 302
        assert response["Location"] == SUBSCRIBE_URL
        assert response["Referrer-Policy"] == "strict-origin"

    first.unpublish()
    for response in (client.get(confirm_url), client.post(confirm_url)):
        assert response.status_code == 404

    subscriber.refresh_from_db()
    assert (subscriber.blog_id, subscriber.status, subscriber.signup_reason) == (second.pk, status, "")

    client.post(reverse("cast:newsletter-unsubscribe", kwargs={"token": subscriber.token}))
    assert not NewsletterSubscriber.objects.exists()


def test_signup_heading_follows_the_newsletter_language(client, blogs):
    site, first, _second = blogs
    enable_newsletter(site, language="de")

    content = client.get(first.url).content.decode()

    assert "Weeknotes per Mail, etwa einmal pro Woche" in content
    assert "E-Mail-Adresse" in content


@pytest.mark.parametrize("theme", FORM_THEMES)
def test_htmx_paging_does_not_repeat_the_form(client, blogs, vite_dev_mode, theme):
    site, first, _second = blogs
    enable_newsletter(site)
    TemplateBaseDirectory.objects.filter(site=site).update(name=theme)

    # Paging replaces the content of #paging-area, so the form has to stand outside of it.
    soup = BeautifulSoup(client.get(first.url).content, "html.parser")
    assert soup.select_one("#paging-area") is not None
    assert soup.select_one("#paging-area .cast-newsletter-form") is None
    response = client.get(first.url, headers={"HX-Request": "true", "HX-Target": "paging-area"})

    assert response.status_code == 200
    assert newsletter_form_actions(response) == []


def test_signup_confirm_and_unsubscribe_through_the_worker(
    client, blogs, run_worker, django_capture_on_commit_callbacks
):
    site, first, second = blogs
    enable_newsletter(site)
    action = newsletter_form_actions(client.get(first.url))[0]

    # The signup queues its confirmation mail when the request's transaction commits.
    with django_capture_on_commit_callbacks(execute=True):
        signup = client.post(action, {"email": READER, "topic": ""})

    assert signup.status_code == 200
    assert mail.outbox == []  # queued for the worker, not sent in the request
    subscriber = NewsletterSubscriber.objects.get(email=READER)
    assert subscriber.blog_id == first.pk
    assert subscriber.status == NewsletterSubscriber.Status.PENDING
    assert not NewsletterSubscriber.objects.filter(blog=second).exists()
    assert "You get my weeknotes, about once a week, and nothing else." in subscriber.signup_text

    run_worker()

    assert len(mail.outbox) == 1
    confirmation = mail.outbox[0]
    assert confirmation.to == [READER]
    assert confirmation.from_email == SENDER
    assert confirmation.subject == "Please confirm: weeknotes from First Synthetic Blog by email"
    assert "to get my weeknotes by email, about once a week" in confirmation.body
    confirm_prefix = reverse("cast:newsletter-confirm", kwargs={"token": "TOKEN"}).removesuffix("TOKEN/")
    match = re.search(rf"http://testserver({re.escape(confirm_prefix)}[\w-]+/)", confirmation.body)
    assert match is not None
    confirm_url = match.group(1)
    confirm_page = client.get(confirm_url)
    assert confirm_page.status_code == 200
    page = confirm_page.content.decode()
    assert "Jochens Blog" in page  # rendered in the site layout
    assert 'class="cast-reading cast-newsletter"' in page
    assert ANALYTICS not in page  # the secret link must not reach analytics
    assert confirm_page["Referrer-Policy"] == "strict-origin"  # nor the next page as referrer

    confirmed = client.post(confirm_url)
    assert confirmed.status_code == 200
    assert "Why did you sign up?" in confirmed.content.decode()
    subscriber.refresh_from_db()
    assert "weeknotes from First Synthetic Blog by email, about once a week" in subscriber.confirmation_text
    assert "Yes, subscribe" in subscriber.confirmation_text
    assert "Thanks for telling me!" in client.post(confirm_url, {"reason": "Curiosity"}).content.decode()
    subscriber.refresh_from_db()
    assert subscriber.signup_reason == "Curiosity"
    assert subscriber.status == NewsletterSubscriber.Status.CONFIRMED
    assert subscriber.blog_id == first.pk

    run_worker()
    assert len(mail.outbox) == 1  # exactly one confirmation mail

    unsubscribe_url = reverse("cast:newsletter-unsubscribe", kwargs={"token": subscriber.token})
    unsubscribe_page = client.get(unsubscribe_url)
    assert unsubscribe_page.status_code == 200
    assert ANALYTICS not in unsubscribe_page.content.decode()
    assert client.post(unsubscribe_url).status_code == 200
    assert not NewsletterSubscriber.objects.filter(email=READER).exists()


def test_whole_post_mail_contains_the_weeknote_links(blogs):
    site, first, _second = blogs
    enable_newsletter(site, content="full", language="en")
    link = {
        "category": "articles",
        "kind": "article",
        "title": "Synthetic article",
        "url": "https://example.org/article/",
        "description": "<p>worth reading</p>",
    }
    post = Post(title="Synthetic weeknotes", slug="synthetic-weeknotes", owner=first.owner)
    post.body = json.dumps([{"type": "overview", "value": [{"type": "weeknote_links", "value": [link]}]}])
    first.add_child(instance=post)

    message = build_issue_mailing(newsletter_site_for(first), post).message_for(
        NewsletterSubscriber(blog=first, email=READER)
    )

    html = message.alternatives[0][0]
    assert '<a href="https://example.org/article/">Synthetic article</a>' in html
    assert "class=" not in html
    assert "- Synthetic article (https://example.org/article/)\n  worth reading" in message.body


def test_restricted_blog_gets_no_form(client, blogs):
    site, first, _second = blogs
    enable_newsletter(site)
    PageViewRestriction.objects.create(page=first, restriction_type=PageViewRestriction.LOGIN)
    client.force_login(create_user(name="newsletter-reader"))

    response = client.get(first.url)

    assert response.status_code == 200
    assert newsletter_form_actions(response) == []


def test_bootstrap4_newsletter_pages_load_no_analytics(client, blogs):
    site, first, _second = blogs
    enable_newsletter(site)
    TemplateBaseDirectory.objects.filter(site=site).update(name="bootstrap4")
    subscriber = NewsletterSubscriber.objects.create(blog=first, email=READER)

    for name in ("cast:newsletter-confirm", "cast:newsletter-unsubscribe"):
        response = client.get(reverse(name, kwargs={"token": subscriber.token}))
        assert response.status_code == 200
        content = response.content.decode()
        assert 'class="cast-newsletter"' in content
        assert "Jochens Blog" in content  # site layout
        assert ANALYTICS not in content
        assert response["Referrer-Policy"] == "strict-origin"


def test_csrf_error_page_on_a_newsletter_link_loads_no_analytics(blogs):
    site, first, _second = blogs
    enable_newsletter(site)
    subscriber = NewsletterSubscriber.objects.create(blog=first, email=READER)
    client = Client(enforce_csrf_checks=True)

    rejected = client.post(reverse("cast:newsletter-confirm", kwargs={"token": subscriber.token}))
    other = client.post(reverse("cast:newsletter-subscribe", kwargs={"slug": first.slug}), {"email": READER})

    assert rejected.status_code == other.status_code == 403
    assert ANALYTICS in other.content.decode()  # the error page normally has it
    assert ANALYTICS not in rejected.content.decode()
    assert rejected["Referrer-Policy"] == "strict-origin"
    assert int(rejected["Content-Length"]) == len(rejected.content)


@pytest.mark.parametrize("sender", ["", settings.DEFAULT_FROM_EMAIL])
def test_no_mail_without_a_sender_of_its_own(client, blogs, run_worker, django_capture_on_commit_callbacks, sender):
    site, first, _second = blogs
    enable_newsletter(site, from_email=sender)

    with django_capture_on_commit_callbacks(execute=True):
        signup = client.post(reverse("cast:newsletter-subscribe", kwargs={"slug": first.slug}), {"email": READER})
    run_worker()

    assert signup.status_code == 200
    assert mail.outbox == []
    assert NewsletterSubscriber.objects.get(email=READER).status == NewsletterSubscriber.Status.PENDING


def test_sentry_events_lose_newsletter_tokens():
    event = {
        "request": {"url": "https://example.org/blogs/newsletter/confirm/s3cr3t-Key_1/?x=1"},
        "breadcrumbs": {"values": [{"message": "GET /blogs/newsletter/unsubscribe/OtherKey/"}]},
        "transaction": "/blogs/newsletter/confirm/<str:token>/",
        "level": 40,
    }

    scrubbed = scrub_newsletter_tokens(event, {})

    assert scrubbed["request"]["url"] == "https://example.org/blogs/newsletter/confirm/[Filtered]/?x=1"
    assert scrubbed["breadcrumbs"]["values"][0]["message"] == "GET /blogs/newsletter/unsubscribe/[Filtered]/"
    assert "s3cr3t" not in repr(scrubbed) and "OtherKey" not in repr(scrubbed)
    assert scrubbed["level"] == 40


def test_sentry_events_lose_repeated_newsletter_keys():
    key = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcde"
    encoded = "".join(f"%{ord(char):02X}" for char in key)
    event = {
        "request": {"url": f"https://example.org/blogs/newsletter/confirm/{key}/", "query_string": f"k={encoded}"},
        "breadcrumbs": {"values": [{"message": f"saw {key}"}]},
    }

    scrubbed = scrub_newsletter_tokens(event, {})

    assert key not in repr(scrubbed)
    assert "query_string" not in scrubbed["request"]


def test_sentry_drops_newsletter_transactions():
    confirm = {"transaction": "/blogs/newsletter/confirm/<str:token>/", "spans": [{"data": {"context": "x"}}]}
    admin = {"transaction": "/cms/x/", "request": {"url": "https://example.org/cms/newsletter-subscribers/"}}
    blog = {"transaction": "/blogs/<slug>/", "request": {"url": "https://example.org/blogs/b/"}}

    assert drop_newsletter_transactions(confirm, {}) is None
    assert drop_newsletter_transactions(admin, {}) is None
    assert drop_newsletter_transactions(blog, {}) == blog


def test_sentry_keys_only_named_in_the_query_string_are_still_filtered():
    key = "ZyXwVuTsRqPoNmLkJiHgFeDcBa9876543210-_zyxwv"
    event = {
        "request": {
            "url": "https://example.org/blogs/newsletter/confirm/AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcde/",
            "query_string": f"next=/blogs/newsletter/unsubscribe/{key}/",
            "headers": {"Referer": f"https://example.org/?{key}"},
        }
    }

    assert key not in repr(scrub_newsletter_tokens(event, {}))
