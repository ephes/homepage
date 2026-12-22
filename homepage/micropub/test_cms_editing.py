"""Micropub posts open in the Wagtail editor, including those stored with ``<br>``."""

import json
import re
from io import StringIO

import pytest
from bs4 import BeautifulSoup
from cast.models import Post
from django.core.management import CommandError, call_command
from django.db.models import TextField
from django.db.models.functions import Cast
from django.urls import reverse
from wagtail.admin.rich_text import get_rich_text_editor_widget
from wagtail.models import Revision

from .test_micropub_permissions import blogs, create, users  # noqa: F401
from .test_micropub_publication import body_html
from .test_photo_images import body_blocks, save_in_cms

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


PHOTO = '<img alt="A &quot;cat&quot; &amp; &lt;dog&gt;" src="https://example.test/a.jpg?w=1&amp;h=2">'
GIF = '<img alt="" src="http://testserver/media/indieweb/media/0123456789abcdef0123456789abcdef.gif">'


def without_block_keys(html):
    return re.sub(r' data-block-key="[^"]*"', "", html)


@pytest.mark.parametrize(
    "html",
    [
        f"<p>{PHOTO}</p>",
        f"<p>{GIF}</p>",
        f"<p>🙂 before {PHOTO} between <b>bold</b> {GIF}{PHOTO}<br/>after</p>",
        f"<p><b>{PHOTO}</b></p>",
        f'<p>See <a href="https://example.test/" rel="nofollow" title="Cat">a <em>cat</em><br/>{PHOTO}{GIF}</a>.</p>',
        f'<ul><li>one {PHOTO}</li><li><a href="https://example.test/">{PHOTO}</a></li></ul><ol><li>{GIF}</li></ol>',
        f"<h2>{PHOTO}</h2><p>text</p><p>{PHOTO}</p>",
    ],
)
def test_photo_in_text_survives_saving_in_the_cms(client, blogs, users, html):  # noqa: F811
    create(users["admin"], **{"mp-channel": ["alpha"], "name": ["Photo"]})
    post = Post.objects.get()
    store(post, paragraph(html))

    for _ in range(2):
        save_in_cms(client, users["admin"], post)

        ((kind, value),) = body_blocks(post)
        assert (kind, without_block_keys(value)) == ("paragraph", html)


@pytest.mark.parametrize("html", [f"<p>{PHOTO}</p>", f'<p><a href="https://example.test/">{PHOTO}</a></p>'])
def test_micropub_post_with_a_foreign_photo_survives_saving_in_the_cms(client, blogs, users, html):  # noqa: F811
    create(users["admin"], **{"mp-channel": ["alpha"], "content": [{"html": html}]})
    post = Post.objects.get()
    assert body_blocks(post) == [("paragraph", html)]

    save_in_cms(client, users["admin"], post)

    ((_, value),) = body_blocks(post)
    assert without_block_keys(value) == html


@pytest.mark.parametrize(
    "html, saved",
    [
        # Markdown renderers put a paragraph into every quote and into the items of loose lists.
        ("<blockquote>\n<p>quoted</p>\n</blockquote><p>own</p>", ["<blockquote>quoted</blockquote>", "<p>own</p>"]),
        (
            "<blockquote><p>one</p>\n<p>two <i>x</i></p></blockquote>",
            ["<blockquote>one<br/><br/>two <i>x</i></blockquote>"],
        ),
        ("<ul>\n<li>\n<p>one</p>\n</li>\n<li><p>two</p></li>\n</ul>", ["<ul><li>one</li><li>two</li></ul>"]),
        (
            "<ul><li><p>one</p><ul><li><p>sub</p></li></ul></li><li>text<p>two</p>tail</li></ul>",
            ["<ul><li>one<ul><li>sub</li></ul></li><li>text<br/><br/>two<br/><br/>tail</li></ul>"],
        ),
        # The editor puts the text of an item before its sublist.
        (
            "<ul><li><p>one</p><ul><li>sub</li></ul><p>two</p></li></ul>",
            ["<ul><li>one<br/><br/>two<ul><li>sub</li></ul></li></ul>"],
        ),
        ("<li>one</li>", ["<ul><li>one</li></ul>"]),
        ("<blockquote><li>one</li></blockquote>", ["<ul><li>one</li></ul>"]),
        # The editor ends a quote at a list, heading or rule: the text after it stays quoted and in its place.
        (
            "<blockquote><p>one</p><ul><li>sub</li></ul><p>two</p></blockquote>",
            ["<blockquote>one</blockquote>", "<ul><li>sub</li></ul>", "<blockquote>two</blockquote>"],
        ),
        ("<blockquote><h2>T</h2><p>one</p></blockquote>", ["<h2>T</h2>", "<blockquote>one</blockquote>"]),
        ("<blockquote>one<hr></blockquote>", ["<blockquote>one</blockquote>", "<p></p><hr/><p></p>"]),
    ],
)
def test_structure_of_micropub_html_survives_saving_in_the_cms(client, blogs, users, html, saved):  # noqa: F811
    create(users["admin"], **{"mp-channel": ["alpha"], "content": [{"html": html}]})
    post = Post.objects.get()

    save_in_cms(client, users["admin"], post)

    assert [without_block_keys(value) for _, value in body_blocks(post)] == saved


@pytest.mark.parametrize(
    "content",
    [
        "```\nx = 1\n```",
        {"html": "<pre>x = 1</pre>"},
        {"html": "<pre><code>x = 1</code></pre>"},
        {"html": '<pre><code class="language-">x = 1</code></pre>'},
    ],
)
def test_code_without_a_language_can_be_saved_in_the_cms(client, blogs, users, content):  # noqa: F811
    """The language of a code block is required in the CMS."""
    create(users["admin"], **{"mp-channel": ["alpha"], "content": [content]})
    post = Post.objects.get()

    save_in_cms(client, users["admin"], post)

    assert body_blocks(post) == [("code", {"language": "text", "source": "x = 1"})]


def test_photo_of_an_old_imported_post_is_not_dropped(client, blogs, users):  # noqa: F811
    """Imported posts have closed ``<img />`` tags and no paragraphs: they opened, but saving lost the photos."""
    create(users["admin"], **{"mp-channel": ["alpha"], "name": ["Old"]})
    post = Post.objects.get()
    link = '<a href="https://example.test/"><img src="https://example.test/{}.jpg"{}><br{}></a>'
    store(post, paragraph(f"Look:<br />\n{link.format(1, ' /', ' /')}"))

    save_in_cms(client, users["admin"], post)

    ((_, value),) = body_blocks(post)
    assert without_block_keys(value) == f"<p>Look:<br/> {link.format(1, '', '/')}</p>"


def test_photo_of_an_old_imported_post_keeps_its_size_and_title(client, blogs, users):  # noqa: F811
    create(users["admin"], **{"mp-channel": ["alpha"], "name": ["Old"]})
    post = Post.objects.get()
    store(post, paragraph('<IMG SRC="https://example.test/1.jpg" WIDTH="320" HEIGHT="200" TITLE="Cat" />'))

    save_in_cms(client, users["admin"], post)

    ((_, value),) = body_blocks(post)
    photo = BeautifulSoup(value, "html.parser").img
    assert photo.attrs == {"src": "https://example.test/1.jpg", "width": "320", "height": "200", "title": "Cat"}


def test_photo_sent_by_the_editor_is_sanitized():
    photo = {
        "type": "PHOTO",
        "mutability": "IMMUTABLE",
        "data": {"html": f"<script>x</script>{PHOTO}<a onclick=x>y</a>"},
    }
    block = {"key": "a", "type": "unstyled", "depth": 0, "text": "🖼", "inlineStyleRanges": []}
    block["entityRanges"] = [{"key": 0, "offset": 0, "length": 1}]
    content = json.dumps({"blocks": [block], "entityMap": {"0": photo}})

    value = get_rich_text_editor_widget().value_from_datadict({"body": content}, {}, "body")

    assert without_block_keys(value) == f"<p>{PHOTO}<a>y</a></p>"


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
