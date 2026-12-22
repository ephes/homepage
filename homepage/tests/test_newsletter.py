"""django-cast's newsletter on the homepage's blog overview (docs/newsletter.rst).

The signup form sits below the post list of the Bootstrap 5 theme and only while the
newsletter is enabled in the site settings. Confirmation mails run on the
``cast_transcripts`` database worker; the tests run that worker once in batch mode
and capture the mail in Django's test outbox. All addresses are synthetic.
"""

import json
import re
from html.parser import HTMLParser

import pytest
from cast.devdata import create_user
from cast.models import Blog, NewsletterSettings, NewsletterSubscriber, Post, TemplateBaseDirectory
from cast.newsletter.mail import build_issue_mailing, newsletter_site_for
from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from wagtail.models import Locale, Page, PageViewRestriction, Site

from homepage.core.newsletter import drop_newsletter_transactions, scrub_newsletter_tokens

READER = "reader@example.org"
SENDER = "Synthetic Blog <newsletter@example.org>"
ANALYTICS = "plausible.io/js/script.js"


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
    """Two synthetic blogs on a Bootstrap 5 site."""
    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    TemplateBaseDirectory.objects.create(site=site, name="bootstrap5")
    owner = create_user(name="newsletter-owner")
    first = Blog(title="First Synthetic Blog", slug="first-synthetic-blog", owner=owner)
    second = Blog(title="Second Synthetic Blog", slug="second-synthetic-blog", owner=owner)
    root.add_child(instance=first)
    root.add_child(instance=second)
    return site, first, second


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


def test_enabled_newsletter_shows_one_form_for_the_current_blog(client, blogs):
    site, first, second = blogs
    enable_newsletter(site, privacy_url="https://example.org/privacy/")

    for blog in (first, second):
        response = client.get(blog.url)
        assert response.status_code == 200
        assert newsletter_form_actions(response) == [reverse("cast:newsletter-subscribe", kwargs={"slug": blog.slug})]
        content = response.content.decode()
        assert content.count('class="cast-reading site-newsletter"') == 1
        assert "New posts by email" in content
        assert 'href="https://example.org/privacy/"' in content
        # The overview keeps the homepage's own template override.
        assert 'id="heroCanvas"' in content


def test_signup_heading_follows_the_newsletter_language(client, blogs):
    site, first, _second = blogs
    enable_newsletter(site, language="de")

    content = client.get(first.url).content.decode()

    assert "Neue Beiträge per Mail" in content
    assert "E-Mail-Adresse" in content


def test_htmx_paging_does_not_repeat_the_form(client, blogs):
    site, first, _second = blogs
    enable_newsletter(site)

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

    run_worker()

    assert len(mail.outbox) == 1
    confirmation = mail.outbox[0]
    assert confirmation.to == [READER]
    assert confirmation.from_email == SENDER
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

    assert client.post(confirm_url).status_code == 200
    subscriber.refresh_from_db()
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
    site, first, second = blogs
    enable_newsletter(site)
    PageViewRestriction.objects.create(page=first, restriction_type=PageViewRestriction.LOGIN)
    client.force_login(create_user(name="newsletter-reader"))

    response = client.get(first.url)

    assert response.status_code == 200
    assert newsletter_form_actions(response) == []
    assert len(newsletter_form_actions(client.get(second.url))) == 1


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
