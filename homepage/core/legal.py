"""Imprint and privacy policy of the main site (docs/legal.rst).

``/impressum/`` and ``/datenschutz/`` belong to ``homepage.portfolio.views``: a
site whose root page is the portfolio gets the portfolio's own pages there. Every
other site gets these pages, once ``HOMEPAGE_LEGAL_PAGES`` is on.
"""

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render

from homepage.portfolio.hosts import PORTFOLIO_URLCONF

TEMPLATES = {"imprint": "pages/impressum.html", "privacy": "pages/datenschutz.html"}


def legal_pages_available(request: HttpRequest) -> bool:
    """Whether this request's host shows the main site's legal pages.

    A portfolio host never does, not even when it has no Wagtail site of its own
    and falls back to the default site. ``PortfolioHostMiddleware`` marks these
    requests with their URL configuration; reading the host again could raise
    ``DisallowedHost`` while an error page is rendered.
    """
    return settings.HOMEPAGE_LEGAL_PAGES and getattr(request, "urlconf", None) != PORTFOLIO_URLCONF


def legal_page(request: HttpRequest, *, page_kind: str) -> HttpResponse:
    if not legal_pages_available(request):
        raise Http404
    return render(request, TEMPLATES[page_kind], {"cast_base_template": "cast/bootstrap5/base.html"})
