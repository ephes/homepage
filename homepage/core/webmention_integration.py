"""
Webmention integration for django-cast blog posts.

This module handles automatic sending of webmentions when blog posts are published
through Wagtail's publishing workflow.

Only publicly accessible publications emit webmentions, and only after the
publication has been committed:

* a page with a Wagtail view restriction (its own or one inherited from an
  ancestor) is neither rendered nor announced, because a webmention tells
  third-party endpoints the source URL and which links the page contains;
* an ``on_commit`` callback queues the outbound work, so a publication inside
  a transaction that is rolled back announces nothing;
* rendering and sending run in the ``cast_transcripts`` worker
  (``homepage.core.webmention_tasks``), so publishing never waits for other
  servers;
* after rendering, the task checks again that the same revision is live
  and publicly accessible on the publishing database and that its canonical
  source URL, resolved from site root paths read from the database instead of
  Wagtail's shared cache, is unchanged.
* queueing, delivery and their failure logging are best effort and never fail
  the committed publication.
"""

import logging
from contextlib import suppress
from functools import partial
from itertools import chain
from urllib.parse import urlsplit, urlunsplit

from django.db import DEFAULT_DB_ALIAS, transaction
from django.dispatch import receiver
from django.urls import get_urlconf, set_urlconf
from wagtail.signals import page_published

logger = logging.getLogger(__name__)
MAX_TARGET_DIAGNOSTIC_LENGTH = 256

# These will be imported inside the function to avoid circular imports
Post = None
Episode = None
WebmentionSender = None


@receiver(page_published)
def send_webmentions_on_publish(sender, **kwargs):
    """
    Schedule webmentions for a published blog post.

    This handler:
    1. Listens for Wagtail page_published signals
    2. Checks if the published page is a django-cast Post or Episode
    3. Ignores pages that are not publicly accessible
    4. Queues the delivery after the surrounding transaction commits

    Nothing is rendered or sent here; the worker does that.
    """
    page = kwargs["instance"]

    if not _load_post_models():
        # django-cast not installed
        return

    database = page._state.db or DEFAULT_DB_ALIAS
    post = page if isinstance(page, (Post, Episode)) else _load_specific_post(page.pk, database)
    if post is None or not _is_publicly_accessible(post, database):
        return

    # Capture only identifiers so delivery can reload the committed publication.
    queue = partial(_queue_webmentions, post.pk, post.live_revision_id, database)
    transaction.on_commit(queue, using=database)


def _load_post_models() -> bool:
    global Post, Episode

    if Post is None or Episode is None:
        try:
            from cast.models import Episode as _Episode
            from cast.models import Post as _Post
        except ImportError:
            return False
        Post = _Post
        Episode = _Episode
    return True


def _is_publicly_accessible(page, database) -> bool:
    """Check the page and its ancestors for restrictions on the publishing database."""
    from wagtail.models import Page, PageViewRestriction

    # Wagtail checks restrictions on the source of each alias.
    pages = Page.objects.using(database).only("alias_of")

    ancestors = page.get_ancestors().using(database).only("alias_of")
    page_ids = set()
    for candidate in chain((page,), ancestors):
        visited = set()
        while candidate.alias_of_id is not None:
            if candidate.pk in visited:
                return False
            visited.add(candidate.pk)
            try:
                candidate = pages.get(pk=candidate.alias_of_id)
            except Page.DoesNotExist:
                return False
        page_ids.add(candidate.pk)
    return not PageViewRestriction.objects.using(database).filter(page_id__in=page_ids).exists()


def _queue_webmentions(page_id, live_revision_id, database) -> None:
    """Queue the webmentions of a committed publication; never raises.

    The publication is done at this point, so a failure here is swallowed: it
    must not turn a successful publication into an error response.
    """
    try:
        # The task module imports this one.
        from homepage.core.webmention_tasks import enqueue_webmention_delivery

        enqueue_webmention_delivery(page_id, live_revision_id, database)
    except Exception as exc:
        # A failing logging handler must not prevent later commit callbacks.
        with suppress(Exception):
            logger.warning("Webmention delivery could not be queued for page %s: %s", page_id, type(exc).__name__)


def _deliver_webmentions(page_id, live_revision_id, database) -> None:
    """Send the webmentions of a committed publication; never raises.

    Runs in the worker. Only the exception class of a failure is logged, because
    the message can quote URLs from the post content; raising would store it in
    the task result.

    With an in-process task backend this runs in the publishing request. The CMS
    also runs on the portfolio host, whose URL configuration serves pages from
    ``/``. Posts live on the main site, so their source URL and their links are
    resolved with the main URL configuration.
    """
    urlconf = get_urlconf()
    set_urlconf(None)
    try:
        # The worker process has not run the signal receiver, which loads them for publishing.
        if not _load_post_models():
            return
        post = _committed_public_post(page_id, live_revision_id, database)
        if post is not None:
            _send_webmentions_for(post)
    except Exception as exc:
        with suppress(Exception):
            logger.warning("Webmention delivery failed for page %s: %s", page_id, type(exc).__name__)
    finally:
        set_urlconf(urlconf)


def _committed_public_post(page_id, live_revision_id, database):
    """Return the committed post to announce, or ``None`` when there is none.

    The page is skipped when it no longer exists or is no longer live, when a
    different revision went live in the meantime (that publication schedules its
    own delivery) and when it is not publicly accessible now.
    """
    post = _load_specific_post(page_id, database)
    if post is None or not post.live or post.live_revision_id != live_revision_id:
        return None
    if not _is_publicly_accessible(post, database):
        return None
    return post


def _load_specific_post(page_id, database):
    """Resolve a Post or Episode on the publishing database."""
    from wagtail.models import Page

    page = Page.objects.using(database).select_related("content_type").filter(pk=page_id).first()
    if page is None:
        return None
    # Wagtail's specific lookup does not carry the alias from the base page.
    model = page.content_type.model_class()
    if model is None or not issubclass(model, (Post, Episode)):
        return None
    return model.objects.using(database).filter(pk=page_id).first()


def _uncached_site_root_paths(database):
    """Wagtail's site root paths read from the publishing database, bypassing the shared cache.

    Mirrors ``Site.get_site_root_paths()`` without ``WAGTAIL_I18N_ENABLED``
    (this project does not enable it): same query, ordering and tuple type.
    """
    from django.conf import settings
    from wagtail.models import Site
    from wagtail.models.sites import SiteRootPath

    if getattr(settings, "WAGTAIL_I18N_ENABLED", False):
        raise RuntimeError("uncached site root paths do not support WAGTAIL_I18N_ENABLED")
    sites = (
        Site.objects.using(database)
        .select_related("root_page", "root_page__locale")
        .order_by("-root_page__url_path", "-is_default_site", "hostname")
    )
    return [
        SiteRootPath(site.id, site.root_page.url_path, site.root_url, site.root_page.locale.language_code)
        for site in sites
    ]


def _send_webmentions_for(post) -> None:
    """Render ``post`` and send webmentions to the external URLs it links to."""
    global WebmentionSender

    # Import webmention sender
    if WebmentionSender is None:
        try:
            from indieweb.senders import WebmentionSender as _WebmentionSender

            WebmentionSender = _WebmentionSender
        except ImportError:
            # django-indieweb not installed
            return

    # The post was loaded from the publishing database for this exact live revision.
    page_id, live_revision_id, database = post.pk, post.live_revision_id, post._state.db
    # Wagtail uses the page's cached paths before consulting the shared cache.
    post._wagtail_cached_site_root_paths = _uncached_site_root_paths(database)
    full_url = post.get_full_url()
    if not full_url:
        # Not reachable through any site, so there is no source URL to announce.
        return

    # Create a minimal request object for rendering
    from django.test import RequestFactory

    request_factory = RequestFactory()
    request = request_factory.get(full_url)

    # Use get_description with render_detail=True to get the full content
    html_content = post.get_description(request=request, render_detail=True, escape_html=False, remove_newlines=False)

    current = _committed_public_post(page_id, live_revision_id, database)
    if current is None:
        return
    # A site's hostname, port or root page may have changed during rendering, and
    # Wagtail's shared site-root-path cache can still name the old one (another
    # process may even refill it from a snapshot taken before the change
    # committed). Read the publishing database again for the recheck.
    current._wagtail_cached_site_root_paths = _uncached_site_root_paths(database)
    if current.get_full_url() != full_url:
        return

    # Send webmentions
    sender = WebmentionSender()
    results = sender.send_webmentions(source_url=full_url, html_content=html_content)

    _log_left_out_links(sender, post.pk, full_url, html_content)

    # Log results
    success_count = sum(1 for r in results if r["success"])
    fail_count = len(results) - success_count

    if results:
        # The page is named by id: its URL holds a slug taken from the title/content.
        print(f"Webmentions sent for page {post.pk}: {success_count} successful, {fail_count} failed")

        # Individual results for debugging. Targets come from the post content, so
        # only scheme, host and path are printed: no query string, fragment or
        # credentials, and no free-form error text (it can quote the full URL).
        for result in results:
            target = _loggable_url(result["target"])
            if result["success"]:
                print(f"  ✓ Sent webmention to {target}")
            else:
                reason = "error" if "error" in result else "rejected"
                print(f"  ✗ Failed to send to {target} ({reason})")


def _log_left_out_links(sender, page_id, source_url, html_content) -> None:
    """Log how many external links of a post django-indieweb did not consider."""
    own_host = urlsplit(source_url).hostname
    external = {url for url in sender.extract_urls(html_content) if _hostname(url) not in (None, own_host)}
    left_out = external.difference(sender.select_target_urls(source_url, html_content))
    if left_out:
        logger.warning(
            "Webmentions for page %s: %d of %d external links left out (limit per host or post, or unsafe address)",
            page_id,
            len(left_out),
            len(external),
        )


def _hostname(url) -> str | None:
    """Return the host of a web address, or ``None`` for every other link."""
    try:
        parts = urlsplit(url)
        return parts.hostname if parts.scheme in ("http", "https") else None
    except ValueError:
        return None


def _loggable_url(url) -> str:
    """Format a bounded, single-line target from the scheme, host, port and path."""
    try:
        parts = urlsplit(str(url))
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        return "<unparseable URL>"
    if ":" in host:
        host = f"[{host}]"
    if port is not None:
        host = f"{host}:{port}"
    target = urlunsplit((parts.scheme, host, parts.path, "", ""))
    suffix = "..."
    remaining = MAX_TARGET_DIAGNOSTIC_LENGTH - len(suffix)
    display = []
    for character in target:
        escaped = character if character.isprintable() else ascii(character)[1:-1]
        if len(escaped) > remaining:
            display.append(suffix)
            break
        display.append(escaped)
        remaining -= len(escaped)
    return "".join(display)
