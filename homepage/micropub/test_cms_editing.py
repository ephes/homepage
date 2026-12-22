"""Micropub posts open in the Wagtail editor, including those stored with ``<br>``."""

import json
from io import StringIO

import pytest
from cast.models import Post
from django.core.management import CommandError, call_command
from django.db.models import TextField
from django.db.models.functions import Cast
from django.urls import reverse
from wagtail.models import Revision

from .test_micropub_permissions import blogs, create, users  # noqa: F401
from .test_micropub_publication import body_html

pytestmark = pytest.mark.django_db

CODE = {"type": "code", "value": {"language": "html", "source": "a<br>b"}, "id": "c0de"}


def open_editor(client, users, post):  # noqa: F811
    client.force_login(users["admin"])
    return client.get(reverse("wagtailadmin_pages:edit", args=[post.pk]))


@pytest.mark.parametrize(
    "content",
    [
        "First line\nsecond line",
        {"html": "<p>First line<br>second line</p>"},
        {"html": "First line<br />second line"},
    ],
)
def test_post_with_a_line_break_opens_in_the_cms(client, blogs, users, content):  # noqa: F811
    create(users["admin"], **{"mp-channel": ["alpha"], "content": [content]})
    post = Post.objects.get()

    assert body_html(post) == "<p>First line<br/>second line</p>"
    response = open_editor(client, users, post)
    assert response.status_code == 200
    assert "First line\\\\nsecond line" in response.content.decode().replace("&quot;", '"')


def test_editor_refuses_a_micropub_photo_instead_of_dropping_it(client, blogs, users):  # noqa: F811
    """The editor cannot represent the ``<img>`` paragraph: saving would delete the photo without a word."""
    create(users["admin"], **{"mp-channel": ["alpha"], "photo": ["https://example.test/a.jpg"], "content": ["a\nb"]})

    with pytest.raises(AssertionError, match="Unmatched tags"):
        open_editor(client, users, Post.objects.get())


# close_line_breaks: posts stored before


def stored_bodies(post):
    """The body of the page and of its latest revision, as stored."""
    page = json.loads(
        Post.objects.annotate(raw=Cast("body", TextField())).values_list("raw", flat=True).get(pk=post.pk)
    )
    revision = json.loads(Revision.objects.get(pk=post.latest_revision_id).content["body"])
    return page, revision


def store(post, *blocks):
    """Store ``blocks`` in the page and its latest revision, as older versions of the converter did."""
    body = [{"type": "overview", "value": list(blocks), "id": "0e"}]
    Post.objects.filter(pk=post.pk).update(body=body)
    revision = Revision.objects.get(pk=post.latest_revision_id)
    revision.content["body"] = json.dumps(body)
    revision.save()


def paragraph(value, identity="ba"):
    return {"type": "paragraph", "value": value, "id": identity}


@pytest.fixture
def old_post(blogs, users):  # noqa: F811
    create(users["admin"], **{"mp-channel": ["alpha"], "name": ["Old"]})
    post = Post.objects.get(slug="old")
    store(post, paragraph("<p>ä<br>b<br/>c &lt;br&gt;</p>"), CODE, paragraph("<p>untouched</p>", "bb"))
    return post


def run(*args):
    output = StringIO()
    call_command("close_line_breaks", *args, stdout=output)
    return output.getvalue()


def test_dry_run_counts_and_changes_nothing(old_post, tmp_path):
    before = stored_bodies(old_post)

    output = run()

    assert "Would change 2 <br> in 2 text blocks of 1 post (published text: 1, latest revision: 1)" in output
    assert stored_bodies(old_post) == before


def test_apply_closes_the_line_breaks_of_text_blocks_only(client, users, old_post, tmp_path):  # noqa: F811
    revisions = Revision.objects.count()
    with pytest.raises(AssertionError, match="Unmatched tags"):
        open_editor(client, users, old_post)

    output = run("--apply", "--backup", str(tmp_path / "backup.json"))

    assert "Changed 2 <br> in 2 text blocks of 1 post" in output
    expected = [paragraph("<p>ä<br/>b<br/>c &lt;br&gt;</p>"), CODE, paragraph("<p>untouched</p>", "bb")]
    for body in stored_bodies(old_post):
        assert body == [{"type": "overview", "value": expected, "id": "0e"}]
    assert open_editor(client, users, old_post).status_code == 200
    assert Revision.objects.count() == revisions
    assert "Would change 0 <br> in 0 text blocks of 0 posts" in run()


def test_restore_puts_the_backed_up_text_back(old_post, tmp_path):
    before = stored_bodies(old_post)
    backup = tmp_path / "backup.json"
    run("--apply", "--backup", str(backup))
    assert backup.stat().st_mode & 0o777 == 0o600

    assert "Would restore 2 text blocks of 1 post, 0 changed since" in run("--restore", str(backup))
    assert stored_bodies(old_post) != before
    assert "Restored 2 text blocks of 1 post, 0 changed since" in run("--restore", str(backup), "--apply")
    assert stored_bodies(old_post) == before


@pytest.mark.parametrize(
    "block",
    [
        paragraph("<p>edited</p>"),
        # Another block took the place of the corrected one and happens to have the same text.
        paragraph("<p>ä<br/>b<br/>c &lt;br&gt;</p>", "new"),
    ],
)
def test_restore_keeps_text_that_was_edited_later(old_post, tmp_path, block):
    backup = tmp_path / "backup.json"
    run("--apply", "--backup", str(backup))
    store(old_post, block)
    edited = stored_bodies(old_post)

    assert "Restored 0 text blocks of 0 posts, 2 changed since" in run("--restore", str(backup), "--apply")
    assert stored_bodies(old_post) == edited


def test_apply_needs_a_new_backup_file(old_post, tmp_path):
    before = stored_bodies(old_post)
    existing = tmp_path / "backup.json"
    existing.write_text("keep")

    with pytest.raises(CommandError):
        run("--apply")
    with pytest.raises(CommandError):
        run("--apply", "--backup", str(existing))

    assert existing.read_text() == "keep"
    assert stored_bodies(old_post) == before
