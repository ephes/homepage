"""Wagtail hooks of the main site."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from wagtail import hooks
from wagtail.models import Page, Site


@hooks.register("before_serve_page")
def leave_the_empty_root_page(page: Page, request: HttpRequest, args, kwargs) -> HttpResponse | None:
    """Lead from ``/blogs/``, Wagtail's own welcome page, to the front page.

    On a portfolio host the page tree starts at the front page, so nothing is left to redirect to.
    """
    home = reverse("home")
    if type(page) is not Page or request.path == home:
        return None
    site = Site.find_for_request(request)
    return redirect(home) if site is not None and page.pk == site.root_page_id else None
