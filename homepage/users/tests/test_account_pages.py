"""What the pages around the login show in the browser."""

import pytest
from django.urls import reverse

from .factories import UserFactory

pytestmark = pytest.mark.usefixtures("site_theme")


@pytest.mark.parametrize("name", ["detail", "update", "list"])
def test_user_pages_have_the_navigation_of_the_site(client, name):
    """The login leads to the own profile page, so it has to lead on from there."""
    user = UserFactory(username="member", is_staff=True)
    client.force_login(user)

    content = client.get(reverse(f"users:{name}", args=[user.username] if name == "detail" else [])).content.decode()

    assert f'href="{reverse("home")}"' in content
    assert f'href="{reverse("account_logout")}"' in content
    assert "css/site-overrides" in content


def test_login_does_not_send_visitors_to_the_closed_sign_up(client):
    content = client.get(reverse("account_login")).content.decode()

    assert reverse("account_signup") not in content


def test_email_page_needs_no_jquery(client):
    client.force_login(UserFactory())

    content = client.get(reverse("account_email")).content.decode()

    assert "action_add" in content
    assert "$(" not in content
