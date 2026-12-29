from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

from cast.views.newsletter import newsletter_subscribe as cast_newsletter_subscribe
from cast.views.theme import select_theme as cast_select_theme
from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_http_methods
from wagtail.models import Site

from .newsletter import WEEKNOTES_BLOG_SLUG, weeknotes_signup_url

User = get_user_model()


@require_http_methods(["GET", "HEAD"])
@cache_control(max_age=60 * 60 * 24, immutable=True, public=True)  # one day
def favicon(request: HttpRequest) -> HttpResponse:
    file = (Path(settings.ROOT_DIR) / "homepage" / "static" / "images" / "favicon.png").open("rb")
    if request.method == "HEAD":
        with file:
            return HttpResponse(headers=FileResponse(file).headers)
    return FileResponse(file)


def sitemap_url(request: HttpRequest) -> str | None:
    """Absolute sitemap URL on the Wagtail site's host, like the sitemap entries.

    The main site and the portfolio host each name their own sitemap. Without
    any Wagtail site (no match and no default) the sitemap answers 404, so
    there is none to name.
    """
    site = Site.find_for_request(request)
    if site is None:
        return None
    return f"{site.root_url}{reverse('sitemap')}"


def without_theme_preview(url: str) -> str:
    """The address without ``?theme=``, which would win over the theme that a visitor just chose."""
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(name, value) for name, value in query if name not in ("theme", "template_base_dir")]
    return url if kept == query else parts._replace(query=urlencode(kept)).geturl()


def select_theme(request: HttpRequest) -> HttpResponse:
    """django-cast's view for the choice of a theme, with a way back that shows this theme."""
    response = cast_select_theme(request)
    if "Location" in response:
        response["Location"] = without_theme_preview(response["Location"])
    return response


def newsletter_subscribe(request: HttpRequest, slug: str) -> HttpResponse:
    """django-cast's signup page for the weeknotes; the address of any other blog leads there.

    The newsletter promises the weeknotes, and subscribers of another blog would
    never get them (docs/newsletter.rst).
    """
    if slug == WEEKNOTES_BLOG_SLUG:
        return cast_newsletter_subscribe(request, slug)
    if not (signup_url := weeknotes_signup_url(request)):
        raise Http404("The weeknotes newsletter is not available.")
    return redirect(signup_url)


@require_http_methods(["GET", "HEAD"])
@cache_control(max_age=60 * 60 * 24, public=True)  # one day
def robots_txt(request: HttpRequest) -> HttpResponse:
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /cms/",
        # Every combination of the django-cast blog index filters is its
        # own URL, and crawlers walk them all. Match each filter parameter
        # at a query parameter boundary (first or later parameter), so
        # look-alikes such as utm_tag_facets stay crawlable.
        "Disallow: /*?date_facets=",
        "Disallow: /*?*&date_facets=",
        "Disallow: /*?tag_facets=",
        "Disallow: /*?*&tag_facets=",
        "Disallow: /*?category_facets=",
        "Disallow: /*?*&category_facets=",
    ]
    if (sitemap := sitemap_url(request)) is not None:
        lines += ["", f"Sitemap: {sitemap}"]
    content = "\n".join(lines)
    return HttpResponse(f"{content}\n", content_type="text/plain; charset=utf-8")


def home(request: HttpRequest) -> HttpResponse:
    """View for the homepage with user profiles."""
    profiles = User.objects.in_bulk(["jochen", "katharina"], field_name="username")
    context = {
        "jochen": profiles.get("jochen"),
        "katharina": profiles.get("katharina"),
        "cast_base_template": "cast/bootstrap5/base.html",
    }
    return render(request, "pages/home.html", context)


def jochen_profile(request: HttpRequest) -> HttpResponse:
    """View for Jochen's profile page with h-card."""
    user = get_object_or_404(User, username="jochen")
    context = {
        "user": user,
        "cast_base_template": "cast/bootstrap5/base.html",  # Default template
    }
    return render(request, "pages/jochen.html", context)
