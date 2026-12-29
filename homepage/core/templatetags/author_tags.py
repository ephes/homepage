"""The author of a post, for the hidden h-card that Webmention receivers read."""

from __future__ import annotations

from typing import Any

from django import template
from indieweb.models import Profile

register = template.Library()


@register.simple_tag(takes_context=True)
def author_profile(context: Any, owner: Any) -> Profile | None:
    """The IndieWeb profile of a post's owner.

    django-cast hands templates an unsaved ``owner`` with nothing but the account name, so
    ``owner.indieweb_profile`` never finds the profile. The posts of a list or feed mostly share
    one owner, so each name is looked up once per request.
    """
    username = getattr(owner, "username", "")
    if not username:
        return None
    request = context.get("request")
    profiles = getattr(request, "_author_profiles", {})
    if username not in profiles:
        profiles[username] = Profile.objects.filter(user__username=username).first()
        if request is not None:
            request._author_profiles = profiles
    return profiles[username]
