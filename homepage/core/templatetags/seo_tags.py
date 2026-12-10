"""Canonical URL, social metadata and feed autodiscovery links (docs/seo.rst)."""

from __future__ import annotations

import logging
from typing import Any

from cast.models import Blog
from cast.models.pages import SOCIAL_COVER_RENDITION_SPEC
from cast.site_lookup import get_site_specific_unrestricted_page_or_404
from django import template
from django.http import Http404
from django.urls import NoReverseMatch, reverse
from django.utils.html import format_html

register = template.Library()
logger = logging.getLogger(__name__)

# Parameters that never change the list: campaign and click tracking.
TRACKING_PARAMETERS = frozenset({"fbclid", "gclid", "mc_cid", "mc_eid", "msclkid"})


def _only_paginated(request: Any) -> bool:
    """True when the query holds nothing but ``page`` and tracking parameters.

    Any other parameter, even an empty one, may filter, search or order the
    list, so the page is not treated as a plain follow-up page.
    """
    return all(key == "page" or key.startswith("utm_") or key in TRACKING_PARAMETERS for key in request.GET.keys())


@register.simple_tag(takes_context=True)
def list_canonical_url(context: Any) -> str:
    """The list URL, with ``?page=N`` for plain follow-up pages.

    django-cast sets ``canonical_url`` to the blog URL on every page of the
    list. Lists with other parameters (filters, searches, orderings) keep
    pointing to the unfiltered list; robots.txt closes the facet filters to
    crawlers.
    """
    url = context["canonical_url"]
    page_number = context.get("page_number") or 1
    request = context.get("request")
    if page_number > 1 and request is not None and _only_paginated(request):
        return f"{url}?page={page_number}"
    return url


def _feed_blog(context: Any, request: Any, slug: str | None) -> Blog | None:
    """The blog whose feeds the page names, or ``None`` when it has no public feed.

    Uses the same check as django-cast's feed routes (a live blog of the
    request's Wagtail site without view restrictions), so a link only appears
    where the feed answers instead of 404.
    """
    if slug is None:
        blog = context.get("blog")
        if not isinstance(blog, Blog):
            return None
        slug = blog.slug
    try:
        return get_site_specific_unrestricted_page_or_404(Blog, request, slug=slug)
    except Http404:
        return None


@register.simple_tag(takes_context=True)
def blog_feed_links(context: Any, slug: str | None = None) -> str:
    """``rel="alternate"`` links to the RSS and Atom feeds of a public blog.

    Without ``slug`` the tag uses the page's ``blog`` (blog lists and posts);
    pages outside a blog name the blog by slug. Only blogs of the request's
    Wagtail site count, so the portfolio host never names the blog feeds.
    """
    request = context.get("request")
    if request is None:
        return ""
    blog = _feed_blog(context, request, slug)
    if blog is None:
        return ""
    try:
        rss_url = reverse("cast:latest_entries_feed", kwargs={"slug": blog.slug})
        atom_url = reverse("cast:latest_entries_atom_feed", kwargs={"slug": blog.slug})
    except NoReverseMatch:
        # A Unicode slug, which the feed routes' slug converter does not match.
        return ""
    return format_html(
        '<link rel="alternate" type="application/rss+xml" title="{} (RSS)" href="{}">\n'
        '<link rel="alternate" type="application/atom+xml" title="{} (Atom)" href="{}">',
        blog.title,
        rss_url,
        blog.title,
        atom_url,
    )


@register.simple_tag(takes_context=True)
def page_url(context: Any) -> str:
    """Absolute URL of the requested path without its query, for ``og:url``."""
    request = context["request"]
    return request.build_absolute_uri(request.path)


@register.simple_tag(takes_context=True)
def blog_social_image(context: Any, blog: Blog) -> dict[str, Any] | None:
    """The blog cover in django-cast's social rendition (a JPEG of up to 1200x630), or ``None``.

    Posts use the same rendition (``SOCIAL_COVER_RENDITION_SPEC``) for their
    ``og:image``, falling back to this blog cover. The card is an extra: when
    the rendition cannot be made (a missing file, a storage error such as an
    S3 ``403``), the list names no image instead of failing.
    """
    cover = blog.cover_image
    if cover is None:
        return None
    try:
        rendition = cover.get_rendition(SOCIAL_COVER_RENDITION_SPEC)
        url = rendition.url
    except Exception:
        logger.exception("Blog %s: no social rendition for cover image %s", blog.pk, cover.pk)
        return None
    request = context.get("request")
    if request is not None:
        url = request.build_absolute_uri(url)
    return {"url": url, "width": rendition.width, "height": rendition.height, "alt": blog.cover_alt_text}
