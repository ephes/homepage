from __future__ import annotations

from cast.follow_links import get_follow_links
from django.utils.functional import SimpleLazyObject

from .legal import legal_pages_available
from .newsletter import weeknotes_signup_url


def default_follow_links(request) -> dict[str, dict[str, str]]:
    return {"default_follow_links": get_follow_links(None)}


def legal_links(request) -> dict[str, bool]:
    """Show the imprint and privacy links in the page footers (docs/legal.rst)."""
    return {"show_legal_links": legal_pages_available(request)}


def weeknotes_newsletter(request) -> dict[str, object]:
    """Link to the newsletter signup from the start page and the footers (docs/newsletter.rst).

    Lazy, so templates without the link cost no database query.
    """
    return {"weeknotes_signup_url": SimpleLazyObject(lambda: weeknotes_signup_url(request))}
