from __future__ import annotations

from cast.follow_links import get_follow_links

from .legal import legal_pages_available


def default_follow_links(request) -> dict[str, dict[str, str]]:
    return {"default_follow_links": get_follow_links(None)}


def legal_links(request) -> dict[str, bool]:
    """Show the imprint and privacy links in the page footers (docs/legal.rst)."""
    return {"show_legal_links": legal_pages_available(request)}
