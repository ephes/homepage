"""Micropub drafts stay unpublished, and posts that must not be public are refused.

Every public surface is also checked with a published post, so an empty page
cannot pass for a hidden draft.
"""

import json
from unittest.mock import patch

import pytest
from cast.models import Post
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django_vite.core.asset_loader import DjangoViteAssetLoader
from indieweb.models import Token
from wagtail.models import PageLogEntry, Revision

from .handler import CastPostMicropubHandler
from .test_media_upload import encode
from .test_micropub_permissions import HOST, blogs, create, users  # noqa: F401
from .test_micropub_publication import published_signals  # noqa: F401

pytestmark = pytest.mark.django_db

LINK = "https://linked.example/target"


@pytest.fixture
def send(client, users):  # noqa: F811
    """Send a create or an update to the endpoint, as a form, as mf2 JSON or as flat JSON."""
    token = Token.objects.create(
        owner=users["publisher"], me=f"http://{HOST}/", client_id="https://client.example/", scope="create update"
    )
    url = reverse("indieweb:micropub")
    headers = {"Authorization": f"Bearer {token.key}"}

    def send(encoding, **properties):
        names = {"mp-channel": "alpha", "content": f'<p>Zebra <a href="{LINK}">link</a></p>', **properties}
        if encoding == "form":
            return client.post(url, {"h": "entry", **names}, headers=headers)
        if encoding == "flat":
            body = {"h": "entry", **names}
        elif encoding == "update":
            body = {"action": "update", **properties}
        else:
            body = {"type": ["h-entry"], "properties": {name: [value] for name, value in names.items()}}
        return client.post(url, json.dumps(body), content_type="application/json", headers=headers)

    return send


@pytest.fixture
def webmentions(settings):
    # Run the queued delivery at once instead of leaving it to the worker.
    immediate = {"BACKEND": "django_tasks.backends.immediate.ImmediateBackend"}
    settings.TASKS = {**settings.TASKS, "cast_transcripts": immediate}
    with patch("indieweb.senders.WebmentionSender.send_webmentions", return_value=[]) as sender:
        with patch("homepage.core.webmention_integration.WebmentionSender", None):
            yield sender


@pytest.fixture
def stored(monkeypatch):
    names = []
    monkeypatch.setattr(default_storage, "save", lambda name, *args, **kwargs: names.append(name) or name)
    return names


@patch.object(DjangoViteAssetLoader, "generate_vite_asset", return_value="")
def public_pages(client, blog, post, _assets):
    """Everything an anonymous visitor can read that lists or shows posts."""
    client.logout()
    cache.clear()  # feeds are cached by URL, also across tests
    blog_url = blog.get_url()
    pages = {
        "post": client.get(post.get_url()),
        "blog": client.get(blog_url),
        "search": client.get(blog_url, {"search": "Zebra"}),
        "rss": client.get(reverse("cast:latest_entries_feed", kwargs={"slug": blog.slug})),
        "sitemap": client.get("/sitemap.xml"),
        "api": client.get(reverse("cast:api:wagtail:pages:listing"), {"type": "cast.Post"}),
        "api detail": client.get(reverse("cast:api:wagtail:pages:detail", args=[post.pk])),
        "facets": client.get(reverse("cast:api:facet-counts-detail", args=[blog.pk])),
    }
    return {
        name: (response.status_code, post.slug in response.content.decode() or "zoo" in response.content.decode())
        for name, response in pages.items()
    }


@pytest.mark.parametrize("encoding", ["form", "mf2", "flat"])
def test_draft_is_saved_and_shown_nowhere(
    client, blogs, send, webmentions, published_signals, django_capture_on_commit_callbacks, encoding  # noqa: F811
):
    with django_capture_on_commit_callbacks(execute=True):
        response = send(encoding, name="Zebra crossing", category="zoo", **{"post-status": "draft"})

    assert response.status_code == 201
    post = Post.objects.get()
    assert response["Location"] == f"http://{HOST}{post.get_url()}"
    assert not post.live and post.has_unpublished_changes
    assert post.first_published_at is None and post.live_revision_id is None
    [revision] = Revision.page_revisions.filter(object_id=str(post.pk))
    assert post.latest_revision_id == revision.pk
    assert list(revision.as_object().tags.names()) == ["zoo"]
    assert "Zebra" in str(revision.as_object().body.raw_data[0])
    actions = PageLogEntry.objects.filter(page=post).values_list("action", flat=True)
    assert sorted(actions) == ["wagtail.create", "wagtail.edit"]
    assert published_signals == [] and webmentions.call_count == 0

    draft = public_pages(client, blogs["alpha"], post)
    assert draft.pop("post") == (404, False)
    assert draft.pop("api detail") == (404, False)
    assert set(draft.values()) == {(200, False)}, draft


@pytest.mark.parametrize("photo", [False, True])
def test_draft_can_be_published_in_the_cms(
    client, blogs, users, send, webmentions, django_capture_on_commit_callbacks, photo  # noqa: F811
):
    extra = {"photo": "https://example.test/a.jpg"} if photo else {}
    send("form", name="Zebra crossing", category="zoo", **{"post-status": "draft"}, **extra)
    post = Post.objects.get()

    client.force_login(users["admin"])
    if not photo:  # the editor does not open Micropub photos, see test_cms_editing.py
        assert client.get(reverse("wagtailadmin_pages:edit", args=[post.pk])).status_code == 200
    publish = reverse("wagtail_bulk_action", args=["wagtailcore", "page", "publish"])
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(f"{publish}?id={post.pk}").status_code == 302

    post.refresh_from_db()
    assert post.live and list(post.tags.names()) == ["zoo"]
    assert webmentions.call_count == 1
    published = public_pages(client, blogs["alpha"], post)
    assert set(published.values()) == {(200, True)}, published


@pytest.mark.parametrize("encoding", ["form", "mf2", "flat"])
@pytest.mark.parametrize("properties", [{}, {"post-status": "published"}, {"visibility": "public"}])
def test_public_posts_are_still_published(blogs, send, webmentions, encoding, properties):  # noqa: F811
    assert send(encoding, name="Hello", **properties).status_code == 201
    assert Post.objects.get().live


REFUSED = [
    ("visibility", "private"),
    ("visibility", "unlisted"),
    ("visibility", "friends"),
    ("post-status", "private"),
]


@pytest.mark.parametrize("encoding", ["form", "mf2", "flat"])
@pytest.mark.parametrize(("name", "value"), REFUSED)
def test_post_that_cannot_be_kept_back_is_refused(blogs, send, webmentions, encoding, name, value):  # noqa: F811
    response = send(encoding, name="Hello", **{name: value})

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
    assert name in response.json()["error_description"]
    assert not Post.objects.exists() and not Revision.objects.exists()


def test_private_draft_is_refused(blogs, send):  # noqa: F811
    assert send("form", **{"post-status": "draft", "visibility": "private"}).status_code == 400
    assert not Post.objects.exists()


def test_private_post_stores_no_photo(blogs, send, stored):  # noqa: F811
    photo = SimpleUploadedFile("a.jpg", encode("JPEG", gps=False), content_type="image/jpeg")
    assert send("form", visibility="private", photo=photo).status_code == 400

    assert stored == []
    assert not Post.objects.exists()


@pytest.mark.parametrize("change", [{"post-status": ["draft"]}, {"visibility": ["private"]}])
def test_update_of_a_published_post_is_refused(blogs, users, send, webmentions, change):  # noqa: F811
    entry = create(users["publisher"], **{"mp-channel": ["alpha"]})

    assert send("update", url=f"http://{HOST}{entry.url}", replace=change).status_code == 400

    post = Post.objects.get()
    assert post.live and post.latest_revision_id == post.live_revision_id


def test_handler_publishes_nothing_it_does_not_know(blogs, users):  # noqa: F811
    """The endpoint refuses such a status; a direct call must not publish it either."""
    CastPostMicropubHandler().create_entry(
        {"content": ["Hello"], "mp-channel": ["alpha"], "post-status": ["queued"]}, users["publisher"]
    )
    assert not Post.objects.get().live
