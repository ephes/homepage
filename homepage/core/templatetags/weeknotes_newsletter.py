"""Signup links and forms for the weeknotes newsletter (docs/newsletter.rst)."""

from __future__ import annotations

from typing import Any

from cast.models import Blog, Post
from django import template
from django.template.loader import render_to_string

from homepage.core.newsletter import WEEKNOTES_BLOG_SLUG, is_weeknote, latest_weeknotes, weeknotes_signup_url

register = template.Library()


@register.simple_tag(takes_context=True)
def weeknotes_signup(context: Any) -> str:
    """The signup form for the end of the weeknotes blog's overview and of its weeknotes.

    Empty everywhere else: below other posts, on other blogs, and while the
    newsletter is off.
    """
    request, blog, page = context.get("request"), context.get("blog"), context.get("page")
    if request is None or blog is None or page is None or blog.slug != WEEKNOTES_BLOG_SLUG:
        return ""
    if not (page.pk == blog.pk or is_weeknote(page)) or not weeknotes_signup_url(request):
        return ""
    return render_to_string("cast/newsletter/_weeknotes_signup.html", {"blog": blog}, request=request)


@register.simple_tag
def latest_weeknotes_of(blog: Blog) -> Post | None:
    return latest_weeknotes(blog)
