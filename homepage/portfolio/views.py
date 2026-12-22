from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import Resolver404, resolve
from django.utils.cache import patch_cache_control
from wagtail import views as wagtail_views
from wagtail.models import Page, Site

from homepage.core.legal import legal_page

from .hosts import PORTFOLIO_URLCONF, is_portfolio_host
from .models import (
    ErrorPageSettings,
    LegalPageSettings,
    PortfolioIndexPage,
    PortfolioSiteSettings,
    get_site_setting_or_default,
)


def _portfolio_index_for_site(site):
    """Return the portfolio landing page if it is ``site``'s root page.

    Only a site that *is* the portfolio gets its legal and error pages. A
    portfolio nested somewhere below another site's root (for example below
    wersdoerfer.de/blogs/) must not provide that site's imprint.
    """

    if site is None:
        return None
    return PortfolioIndexPage.objects.live().public().filter(pk=site.root_page_id).first()


def _wagtail_page_for_request(request, path):
    """Return an exact live Wagtail route result for ``path``, if present."""

    route_result = Page.route_for_request(request, path)
    if route_result is None:
        return None
    # Keep the full live route result. Do not apply ``public()`` here: a page may
    # deliberately carry a view restriction, which Wagtail enforces when it
    # serves the mounted route. RoutablePageMixin also uses the arguments to
    # distinguish a sub-route from the owning page's root URL.
    return route_result


def _portfolio_shell_context(*, site, portfolio_index=None, include_legal_sections=False):
    """Build one site's utility-page shell without exposing lookup internals."""

    if portfolio_index is None:
        portfolio_index = _portfolio_index_for_site(site)
    portfolio_projects = (
        list(portfolio_index.get_portfolio_navigation_projects().order_by("path")) if portfolio_index else []
    )
    portfolio_site_settings = get_site_setting_or_default(PortfolioSiteSettings, site)
    legal_defaults = {} if include_legal_sections else {"imprint_sections": [], "privacy_sections": []}
    portfolio_legal_settings = get_site_setting_or_default(LegalPageSettings, site, **legal_defaults)
    return {
        "portfolio_index": portfolio_index,
        # The shell only has a portfolio when it is the site root, so the legal routes exist.
        "portfolio_legal_available": portfolio_index is not None,
        "portfolio_projects": portfolio_projects,
        "portfolio_site_settings": portfolio_site_settings,
        "portfolio_legal_settings": portfolio_legal_settings,
    }


def error_501(request):
    """Render the site-specific, editable placeholder with its real status."""

    site = Site.find_for_request(request)
    context = _portfolio_shell_context(site=site)
    error_settings = get_site_setting_or_default(ErrorPageSettings, site)
    portfolio_index = context["portfolio_index"]
    featured_projects = list(portfolio_index.get_portfolio_projects()[:2]) if portfolio_index else []
    return render(
        request,
        "portfolio/501.html",
        {
            **context,
            "error_settings": error_settings,
            "featured_projects": featured_projects,
        },
        status=501,
    )


def _legal_page(request, *, page_kind):
    """Render one request-site legal document from shared editable settings."""

    site = Site.find_for_request(request)
    route_path = request.path_info.removeprefix("/")
    wagtail_route = _wagtail_page_for_request(request, route_path)
    if wagtail_route is not None:
        wagtail_page, route_args, route_kwargs = wagtail_route
        if route_args or route_kwargs:
            # A routable page can own the legal-looking path as a sub-route.
            # Its canonical page URL does not encode that route, so redirecting
            # there would silently discard the matched endpoint and arguments.
            return wagtail_views.serve(request, route_path)

        # These compatibility routes precede Wagtail's catch-all. Preserve an
        # explicitly published page on every request site, including the site
        # that also owns the portfolio landing page. Wagtail derives the URL
        # from its actual mount point and Django's active script prefix.
        canonical_url = wagtail_page.get_url(request=request)
        if canonical_url != request.path:
            return redirect(canonical_url)
        # If Wagtail is mounted at the root, redirecting would loop back into
        # this compatibility route. Delegate to Wagtail's complete serving
        # pipeline instead so the published page still takes precedence.
        return wagtail_views.serve(request, route_path)

    portfolio_index = _portfolio_index_for_site(site)
    if portfolio_index is None:
        # A live collision was already redirected above. Without one, a site
        # that has no portfolio must not receive the portfolio's legal defaults:
        # it gets the main site's own pages, or a 404 while they are switched off.
        return legal_page(request, page_kind=page_kind)

    context = _portfolio_shell_context(
        site=site,
        portfolio_index=portfolio_index,
        include_legal_sections=True,
    )
    legal_settings = context["portfolio_legal_settings"]
    if page_kind == "imprint":
        title = legal_settings.imprint_title
        sections = legal_settings.imprint_sections
    else:
        title = legal_settings.privacy_title
        sections = legal_settings.privacy_sections
    return render(
        request,
        "portfolio/legal_page.html",
        {
            **context,
            "legal_settings": legal_settings,
            "legal_page_kind": page_kind,
            "legal_title": title,
            "legal_sections": sections,
            "top_anchor": "seitenanfang",
        },
    )


def imprint(request):
    return _legal_page(request, page_kind="imprint")


def privacy(request):
    return _legal_page(request, page_kind="privacy")


def _http_error(request, status, title, text):
    """Render a plain error page that needs no route of the main site."""

    return render(
        request,
        "portfolio/http_error.html",
        {"status_title": title, "status_text": text},
        status=status,
    )


def page_not_found(request, exception=None):
    return _http_error(request, 404, "Seite nicht gefunden", "Diese Seite gibt es nicht (mehr).")


def server_error(request):
    return _http_error(request, 500, "Fehler", "Da ist etwas schiefgegangen. Bitte versuch es später noch einmal.")


def bad_request(request, exception=None):
    return _http_error(request, 400, "Ungültige Anfrage", "Diese Anfrage konnte nicht verarbeitet werden.")


def permission_denied(request, exception=None):
    return _http_error(request, 403, "Kein Zugriff", "Diese Seite ist nicht öffentlich.")


def admin_theme_css(request):
    """Brand the Wagtail admin on portfolio hosts only; other hosts keep Wagtail's look."""

    if not is_portfolio_host(request.get_host().rsplit(":", 1)[0]):
        response = HttpResponse("", content_type="text/css")
    else:
        stylesheet_url = static("portfolio/admin.css")
        if settings.DEBUG:
            stylesheet_path = finders.find("portfolio/admin.css")
            if stylesheet_path:
                stylesheet_url = f"{stylesheet_url}?v={Path(stylesheet_path).stat().st_mtime_ns}"
        response = redirect(stylesheet_url)
    patch_cache_control(response, no_cache=True)
    return response


def not_found_fallback(request, *args, **kwargs):
    """End URL resolution on portfolio hosts, keeping Django's append-slash redirect."""

    if settings.APPEND_SLASH and not request.path_info.endswith("/"):
        try:
            match = resolve(f"{request.path_info}/", urlconf=PORTFOLIO_URLCONF)
        except Resolver404:
            match = None
        if match is not None and match.func is not not_found_fallback:
            safe_method = request.method in {"GET", "HEAD", "OPTIONS", "TRACE"}
            return redirect(
                request.get_full_path(force_append_slash=True),
                permanent=safe_method,
                preserve_request=not safe_method,
            )
    raise Http404
