import io
import json
from datetime import datetime, timezone

import pytest
from cast.models import Blog, Gallery, Post
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from wagtail.images import get_image_model
from wagtail.images.tests.utils import get_test_image_file
from wagtail.models import Collection, Locale, Page, PageViewRestriction

pytestmark = pytest.mark.django_db


@pytest.fixture
def blog():
    if Collection.get_first_root_node() is None:
        Collection.add_root(instance=Collection(name="Root"))
    root = Page.get_first_root_node()
    if root is None:
        Locale.objects.get_or_create(language_code="en")
        root = Page.add_root(instance=Page(title="Root"))
    return root.add_child(instance=Blog(title="Journal", slug="journal"))


def audit(*args):
    out = io.StringIO()
    call_command("content_audit", *args, stdout=out)
    return out.getvalue()


def is_read_only(sql):
    # PostgreSQL runs QuerySet.iterator() through a server-side cursor: DECLARE ... CURSOR FOR SELECT.
    sql = sql.lstrip().upper()
    if sql.startswith("DECLARE "):
        sql = sql.partition(" CURSOR ")[2].partition("FOR ")[2]
    return sql.startswith("SELECT")


def make_image(title, description=""):
    return get_image_model().objects.create(title=title, description=description, file=get_test_image_file())


def test_read_only_editorial_findings(blog):
    direct = make_image("Camera")
    gallery_image = make_image(" ", " ")
    described = make_image("Dinner", "Plates on a table")
    post = blog.add_child(instance=Post(title="Dinner", search_description=" ", cover_image=described))
    post.images.add(direct, described)
    gallery = Gallery.objects.create()
    gallery.images.add(direct, gallery_image)
    post.galleries.add(gallery)
    blog.cover_image = described
    blog.save(update_fields=["cover_image"])
    inherited = blog.add_child(instance=Post(title="Inherited", search_description="Teaser"))
    blog.add_child(instance=Post(title="Clean", cover_image=direct, cover_alt_text="Table", search_description="Menu"))

    with CaptureQueriesContext(connection) as queries:
        report = json.loads(audit("--json"))["blogs"][0]
    assert all(is_read_only(query["sql"]) for query in queries)
    assert report["counts"] == dict(posts=3, images=6, missing_images=4, missing_search_descriptions=1)
    first, second = report["findings"]
    assert first["id"] == inherited.pk
    assert first["missing_images"] == [{"id": described.pk, "roles": ["blog cover"], "empty_alt": True}]
    assert second == {
        "id": post.pk,
        "edit_url": reverse("wagtailadmin_pages:edit", args=[post.pk]),
        "title": "Dinner",
        "missing_search_description": True,
        "missing_images": [
            {"id": direct.pk, "roles": ["direct", "gallery"], "empty_alt": False},
            {"id": gallery_image.pk, "roles": ["gallery"], "empty_alt": True},
            {"id": described.pk, "roles": ["post cover"], "empty_alt": True},
        ],
    }
    text = audit("--blog", blog.slug)
    assert second["edit_url"] in text
    assert "Missing search_description" in text
    assert "title fallback" in text
    assert "Checked 3 posts and 6 images" in text


def test_filters_apply_before_per_blog_limit(blog):
    root = blog.get_parent()
    other = root.add_child(instance=Blog(title="Other"))
    for parent in (blog, other):
        for day in (1, 2, 2):
            parent.add_child(
                instance=Post(title=f"Post {day}", visible_date=datetime(2026, 6, day, 12, tzinfo=timezone.utc))
            )
    hidden = blog.add_child(instance=Post(title="Private"))
    PageViewRestriction.objects.create(page=hidden, restriction_type="login")
    blog.add_child(instance=Post(title="Draft", live=False))
    reports = json.loads(audit("--since", "2026-06-02", "--limit", "1", "--json"))["blogs"]
    assert [report["slug"] for report in reports] == [blog.slug, other.slug]
    for report, parent in zip(reports, (blog, other), strict=True):
        newest = Post.objects.child_of(parent).filter(title="Post 2").latest("pk")
        assert [row["id"] for row in report["findings"]] == [newest.pk]

    PageViewRestriction.objects.create(page=other, restriction_type="login")
    selected = json.loads(audit("--since", "2026-06-02", "--json"))["blogs"]
    assert [(report["slug"], report["counts"]["posts"]) for report in selected] == [("journal", 2)]
    with pytest.raises(CommandError, match="No public blog"):
        audit("--blog", other.slug)
    with pytest.raises(CommandError, match="positive"):
        audit("--limit", "0")


def test_by_image_lists_each_edit_once(blog):
    image = make_image("Camera")
    gallery = Gallery.objects.create()
    gallery.images.add(image)
    blog.cover_image = image
    blog.save(update_fields=["cover_image"])
    first = blog.add_child(instance=Post(title="First"))
    second = blog.add_child(instance=Post(title="Second"))
    for post in (first, second):
        post.galleries.add(gallery)
    second.images.add(image)
    other_blog = blog.get_parent().add_child(instance=Blog(title="Other"))
    separate = other_blog.add_child(instance=Post(title="Own cover", cover_image=image))
    separate.images.add(image)
    hidden = blog.add_child(instance=Post(title="Draft", live=False, cover_image=image))
    hidden.galleries.add(gallery)

    tasks = json.loads(audit("--by-image", "--json"))["image_tasks"]
    assert len(tasks) == 3
    assert {task["image_id"] for task in tasks} == {image.pk}
    assert {
        (task["owner_type"], task["owner_id"]): (task["roles"], task["post_ids"], task["empty_alt"]) for task in tasks
    } == {
        ("image", image.pk): (["direct", "gallery"], [first.pk, second.pk, separate.pk], False),
        ("blog", blog.pk): (["blog cover"], [first.pk, second.pk], True),
        ("post", separate.pk): (["post cover"], [separate.pk], True),
    }

    assert set(audit("--by-image", "--blog", blog.slug).splitlines()) == {
        f"Image {image.pk} (direct, gallery): title fallback; edit image {image.pk}; posts: {first.pk}, {second.pk}",
        f"Image {image.pk} (blog cover): empty alt; edit blog {blog.pk}; posts: {first.pk}, {second.pk}",
    }
