"""Site rules around django-cast's newsletter (docs/newsletter.rst).

* The newsletter carries the weeknotes of one blog. :func:`weeknotes_signup_url`
  decides whether pages link to its signup page.
* Newsletter mail only leaves with a sender of its own that an editor set in the
  Newsletter settings. A blank sender falls back to ``DEFAULT_FROM_EMAIL``;
  :class:`ConfiguredSenderEmailBackend` refuses mail from that address.
* Confirmation and unsubscribe URLs carry the subscriber's secret key.
  :func:`newsletter_link_privacy` keeps it from analytics and referrers,
  :func:`scrub_newsletter_tokens` removes it from Sentry events.
"""

from __future__ import annotations

import re
from email.utils import parseaddr
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.core import mail
from django.core.mail.backends.base import BaseEmailBackend
from django.http import Http404, HttpRequest
from django.urls import reverse

from homepage.portfolio.hosts import PORTFOLIO_URLCONF

if TYPE_CHECKING:
    from cast.models import Blog, Post

# The newsletter setting covers the whole site; the texts and links are for this blog.
WEEKNOTES_BLOG_SLUG = "ephes_blog"
WEEKNOTE_SLUG_PREFIX = "weeknotes-"

# Matches the URL path of django-cast's confirmation and unsubscribe pages, wherever
# the cast URLs are mounted; group 2 is the subscriber's key.
NEWSLETTER_TOKEN = re.compile(r"(/newsletter/(?:confirm|unsubscribe)/)([^/?#\s\"'<>]+)")
FILTERED = "[Filtered]"
# The analytics script of the site templates (cast/bootstrap4/base.html, cast/bootstrap5/base.html).
ANALYTICS_SCRIPT = re.compile(rb"[ \t]*<script\b[^>]*\bsrc=\"https://plausible\.io/[^\"]*\"[^>]*>\s*</script>\n?")


def is_weeknote(page: Any) -> bool:
    return page.slug.startswith(WEEKNOTE_SLUG_PREFIX)


def latest_weeknotes(blog: Blog) -> Post | None:
    """The newest weeknotes everybody can read."""
    from cast.models import Post

    weeknotes = Post.objects.live().public().child_of(blog).filter(slug__startswith=WEEKNOTE_SLUG_PREFIX)
    return weeknotes.order_by("-visible_date").first()


def weeknotes_signup_url(request: HttpRequest) -> str:
    """Path of the weeknotes signup page, or "" where that page would answer 404.

    That is the case while the newsletter is off, on other Wagtail sites and
    portfolio hosts, and for a restricted or unpublished blog.
    """
    from cast.models import Blog, NewsletterSettings
    from cast.site_lookup import get_site_specific_unrestricted_page_or_404
    from wagtail.models import Site

    if getattr(request, "urlconf", None) == PORTFOLIO_URLCONF:
        return ""
    site = Site.find_for_request(request)
    if site is None or not NewsletterSettings.objects.filter(site=site, enabled=True).exists():
        return ""
    try:
        get_site_specific_unrestricted_page_or_404(Blog, request, slug=WEEKNOTES_BLOG_SLUG)
    except Http404:
        return ""
    return reverse("cast:newsletter-subscribe", kwargs={"slug": WEEKNOTES_BLOG_SLUG})


class NewsletterSenderNotConfigured(Exception):
    """The sender of a newsletter mail is not one an editor configured for it."""


def _address(value: str) -> str:
    return parseaddr(value or "")[1].strip().lower()


def configured_sender_addresses() -> set[str]:
    """Sender addresses set in a Newsletter settings record, without ``DEFAULT_FROM_EMAIL``.

    A blank sender falls back to ``DEFAULT_FROM_EMAIL``, so that address can never
    prove that an editor chose the sender of a site; it is excluded even when
    entered explicitly.
    """
    from cast.models import NewsletterSettings

    senders = NewsletterSettings.objects.exclude(from_email="").values_list("from_email", flat=True)
    return {address for address in map(_address, senders) if address} - {_address(settings.DEFAULT_FROM_EMAIL)}


class ConfiguredSenderEmailBackend(BaseEmailBackend):
    """Pass newsletter mail to the project's email backend only with a configured sender.

    Set as ``CAST_NEWSLETTER_MAILER``. A refused mail raises, so django-cast records
    it as failed (``NewsletterSenderNotConfigured``) instead of sending it.
    """

    def __init__(self, fail_silently: bool = False, **kwargs: Any) -> None:
        # The wrapped backend handles fail_silently; Django 6.1 deprecates it on BaseEmailBackend.
        super().__init__()
        self.connection = mail.get_connection(fail_silently=fail_silently, **kwargs)

    def open(self):
        return self.connection.open()

    def close(self):
        return self.connection.close()

    def send_messages(self, email_messages):
        if not email_messages:
            return 0
        allowed = configured_sender_addresses()
        for message in email_messages:
            if _address(message.from_email) not in allowed:
                raise NewsletterSenderNotConfigured("Set a sender of its own in the Newsletter settings.")
        return self.connection.send_messages(email_messages)


def newsletter_link_privacy(get_response):
    """Keep the key in confirmation and unsubscribe URLs away from third parties.

    For every response on those paths, including error pages such as a failed
    CSRF check: remove the analytics script, which reports the page URL, and send
    only the origin as referrer (django-cast sets "same-origin", which would hand
    the full URL to the next page and its analytics). "strict-origin" keeps the
    ``Origin`` header that Django's CSRF check reads.
    """

    def middleware(request):
        response = get_response(request)
        if NEWSLETTER_TOKEN.search(request.path_info):
            response["Referrer-Policy"] = "strict-origin"
            content_type = response.get("Content-Type", "")
            if not getattr(response, "streaming", False) and content_type.startswith("text/html"):
                response.content = ANALYTICS_SCRIPT.sub(b"", response.content)
                if response.has_header("Content-Length"):
                    response["Content-Length"] = str(len(response.content))
        return response

    return middleware


def _collect_tokens(value: Any, tokens: set[str]) -> None:
    if isinstance(value, str):
        tokens.update(match.group(2) for match in NEWSLETTER_TOKEN.finditer(value))
    elif isinstance(value, dict):
        for key, item in value.items():
            _collect_tokens(key, tokens)
            _collect_tokens(item, tokens)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _collect_tokens(item, tokens)


def _scrub(value: Any, tokens: list[str]) -> Any:
    if isinstance(value, str):
        value = NEWSLETTER_TOKEN.sub(rf"\g<1>{FILTERED}", value)
        for token in tokens:
            value = value.replace(token, FILTERED)
        return value
    if isinstance(value, dict):
        return {_scrub(key, tokens): _scrub(item, tokens) for key, item in value.items()}
    if isinstance(value, list):
        return [_scrub(item, tokens) for item in value]
    if isinstance(value, tuple):
        return tuple(_scrub(item, tokens) for item in value)
    return value


def scrub_newsletter_tokens(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any]:
    """Sentry ``before_send``: filter newsletter keys from error events.

    Replaces the key in every confirmation or unsubscribe URL and every other
    copy of such a key in the event, and drops the query string of events on
    those pages.
    Production sends no stack locals to Sentry.
    """
    found: set[str] = set()
    _collect_tokens(event, found)
    request = event.get("request")
    if isinstance(request, dict) and NEWSLETTER_TOKEN.search(str(request.get("url") or "")):
        # The pages take no query parameters; a copy of the key there may be encoded.
        request.pop("query_string", None)
    # Real keys have 43 characters; the bound keeps django-cast's "test" key of
    # test mails from replacing ordinary words.
    tokens = sorted((token for token in found if len(token) >= 16), key=len, reverse=True)
    return _scrub(event, tokens)


def drop_newsletter_transactions(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Sentry ``before_send_transaction``: send no performance data of newsletter pages.

    Their template spans carry the render context (subscriber addresses, keys).
    This covers the public pages and the admin pages with "newsletter" in the URL.
    """
    request_url = (event.get("request") or {}).get("url") or ""
    if "newsletter" in f"{event.get('transaction') or ''} {request_url}".lower():
        return None
    return scrub_newsletter_tokens(event, hint)
