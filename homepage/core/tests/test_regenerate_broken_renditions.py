from __future__ import annotations

import gc
import io
import weakref
from collections import Counter

import pytest
from cast.models import Blog, Gallery, Post
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.db.models import QuerySet
from PIL import Image
from wagtail.images import get_image_model
from wagtail.images.models import Filter
from wagtail.images.tests.utils import get_test_image_file
from wagtail.models import Collection, Locale, Page, Site

from homepage.core.management.commands import regenerate_broken_renditions as repair

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def root_collection():
    if Collection.get_first_root_node() is None:
        Collection.add_root(instance=Collection(name="Root"))


@pytest.fixture
def site_root():
    root = Page.get_first_root_node()
    if root is None:
        Locale.objects.get_or_create(language_code="en")
        root = Page.add_root(instance=Page(title="Root", slug="root"))
    return root.add_child(instance=Page(title="Home", slug="rendition-repair-home"))


def make_image(title):
    return get_image_model().objects.create(title=title, file=get_test_image_file(filename=f"{title}.png"))


def make_rendition(image, spec="width-100"):
    return image.create_rendition(Filter(spec=spec))


def make_post(blog, slug, *, images=(), gallery_images=()):
    post = blog.add_child(instance=Post(title=slug, slug=slug))
    post.images.add(*images)
    if gallery_images:
        gallery = Gallery.objects.create()
        gallery.images.add(*gallery_images)
        post.galleries.add(gallery)
    return post


def remove_file(rendition):
    rendition.file.storage.delete(rendition.file.name)
    assert not rendition.file.storage.exists(rendition.file.name)


def stored(rendition):
    """A fresh copy of the row; refresh_from_db would try to read a missing file."""
    return type(rendition).objects.get(pk=rendition.pk)


def file_exists(rendition):
    fresh = stored(rendition)
    return fresh.file.storage.exists(fresh.file.name)


class StorageError(Exception):
    def __init__(self, status):
        super().__init__(f"storage answered {status}")
        self.status = status


@pytest.fixture
def forbid_regeneration(monkeypatch):
    """Call the returned function once the fixtures exist: from then on nothing may be replaced."""

    def fail(*args, **kwargs):
        raise AssertionError("no rendition may be generated, saved or deleted")

    def activate():
        model = get_image_model()
        monkeypatch.setattr(model, "generate_rendition_file", fail)
        monkeypatch.setattr(model, "create_rendition", fail)
        monkeypatch.setattr(model.get_rendition_model(), "delete", fail)
        monkeypatch.setattr(model.get_rendition_model(), "save", fail)

    return activate


@pytest.mark.parametrize("status", [503, 429, 403, 301])
def test_unknown_storage_state_never_deletes_or_regenerates(monkeypatch, forbid_regeneration, status):
    image = make_image("unknown")
    rendition = make_rendition(image)
    before = (rendition.pk, rendition.file.name)

    def exists(name):
        raise StorageError(status)

    monkeypatch.setattr(rendition.file.storage, "exists", exists)
    forbid_regeneration()

    result = repair.regenerate_renditions_for_image(image)

    assert result.regenerated == [] and result.failed == []
    assert result.unknown == [
        (rendition.pk, before[1], f"storage check failed: StorageError('storage answered {status}')")
    ]
    monkeypatch.undo()
    assert (stored(rendition).pk, stored(rendition).file.name) == before
    assert file_exists(rendition)


def test_existing_rendition_is_left_alone(forbid_regeneration):
    image = make_image("healthy")
    make_rendition(image)
    forbid_regeneration()

    result = repair.regenerate_renditions_for_image(image)

    assert not result.regenerated and not result.incomplete


def test_missing_rendition_is_regenerated_on_the_same_row():
    image = make_image("missing")
    rendition = make_rendition(image)
    healthy = make_rendition(image, "width-50")
    remove_file(rendition)

    result = repair.regenerate_renditions_for_image(image)

    assert [r.pk for r in result.regenerated] == [rendition.pk]
    assert not result.incomplete
    assert file_exists(rendition) and file_exists(healthy)
    assert stored(rendition).filter_spec == "width-100"
    assert image.renditions.count() == 2


def make_split_image():
    pixels = Image.new("RGB", (80, 40), "red")
    pixels.paste("blue", (40, 0, 80, 40))
    data = io.BytesIO()
    pixels.save(data, format="PNG")
    return get_image_model().objects.create(
        title="split",
        file=ContentFile(data.getvalue(), name="split.png"),
        focal_point_x=20,
        focal_point_y=20,
        focal_point_width=4,
        focal_point_height=4,
    )


def test_stale_focal_key_is_skipped_before_rendering(site_root, monkeypatch):
    image = make_split_image()
    rendition = make_rendition(image, "fill-20x20-c100")
    remove_file(rendition)
    blog = site_root.add_child(instance=Blog(title="Stale", slug="stale"))
    make_post(blog, "old-crop", images=[image])
    image.focal_point_x = 60
    image.save(update_fields=["focal_point_x"])
    monkeypatch.setattr(type(image), "generate_rendition_file", lambda *args: pytest.fail("stale crop rendered"))

    stdout, stderr = run_command(blog.slug)
    assert f"rendition {rendition.pk} ({rendition.file.name}) skipped: stale focal point key" in stdout
    assert stderr == ""
    assert stored(rendition).file.name == rendition.file.name


def test_new_crop_seen_through_an_outdated_image_is_retryable():
    outdated = make_split_image()
    type(outdated).objects.filter(pk=outdated.pk).update(focal_point_x=60)
    current = type(outdated).objects.get(pk=outdated.pk)
    rendition = make_rendition(current, "fill-20x20-c100")
    remove_file(rendition)

    result = repair.regenerate_renditions_for_image(outdated)
    assert "Source image changed before regeneration" in result.failed[0][2]
    assert not result.stale
    assert not file_exists(rendition)
    assert not repair.regenerate_renditions_for_image(current).incomplete
    assert file_exists(rendition)


def test_focus_moved_after_loading_skips_the_row_without_rendering(monkeypatch):
    loaded = make_split_image()
    rendition = make_rendition(loaded, "fill-20x20-c100")
    remove_file(rendition)
    type(loaded).objects.filter(pk=loaded.pk).update(focal_point_x=60)
    monkeypatch.setattr(type(loaded), "generate_rendition_file", lambda *args: pytest.fail("stale crop rendered"))

    result = repair.regenerate_renditions_for_image(loaded)
    assert result.stale == [(rendition.pk, rendition.file.name)]
    assert not result.incomplete


def test_attachment_locks_the_image_before_the_rendition():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    image = make_split_image()
    rendition = make_rendition(image, "width-40")
    remove_file(rendition)
    image_table = connection.ops.quote_name(type(image)._meta.db_table)
    rendition_table = connection.ops.quote_name(type(rendition)._meta.db_table)

    with CaptureQueriesContext(connection) as queries:
        assert not repair.regenerate_renditions_for_image(image).incomplete
    statements = [query["sql"] for query in queries.captured_queries]
    update = next(i for i, sql in enumerate(statements) if sql.startswith(f"UPDATE {rendition_table}"))
    locked = [sql for sql in statements[:update] if sql.startswith("SELECT")][-2:]
    assert f"FROM {image_table}" in locked[0]
    assert f"FROM {rendition_table}" in locked[1]


def test_locked_rendition_is_a_retryable_failure_without_waiting(monkeypatch, repair_storage):
    from django.db import DatabaseError, connection

    image = make_split_image()
    rendition = make_rendition(image, "width-40")
    remove_file(rendition)
    rendition_model = type(rendition)
    calls = []
    original = QuerySet.select_for_update

    def select_for_update(self, *args, **kwargs):
        if self.model is rendition_model:
            calls.append(kwargs)
            error = DatabaseError("could not obtain lock on row")
            error.__cause__ = type("LockNotAvailable", (Exception,), {"sqlstate": "55P03"})()
            raise error
        return original(self, *args, **kwargs)

    monkeypatch.setattr(connection.features, "has_select_for_update_nowait", True)
    monkeypatch.setattr(QuerySet, "select_for_update", select_for_update)
    result = repair.regenerate_renditions_for_image(image)

    assert calls == [{"of": ("self",), "nowait": True}]
    assert "Rendition is locked by another change" in result.failed[0][2]
    assert stored(rendition).file.name == rendition.file.name
    assert repair_storage.listdir("images")[1] == []


@pytest.mark.parametrize(
    ("spec", "update", "conflict"),
    [
        ("fill-20x20-c100", {}, False),
        ("fill-20x20-c100", {"focal_point_x": 60}, True),
        ("fill-20x20-c100", {"title": "renamed"}, False),
        ("width-40", {"focal_point_x": 60}, False),
        ("width-40", {"file": "original_images/other.png"}, True),
        ("width-40", {"file_hash": "0" * 40}, True),
    ],
)
def test_attachment_uses_current_source(monkeypatch, repair_storage, spec, update, conflict):
    image = make_split_image()
    rendition = make_rendition(image, spec)
    remove_file(rendition)
    generate = image.generate_rendition_file

    def render(rendition_filter):
        output = generate(rendition_filter)
        if update:
            type(image).objects.filter(pk=image.pk).update(**update)
        return output

    monkeypatch.setattr(image, "generate_rendition_file", render)
    result = repair.regenerate_renditions_for_image(image)
    if conflict:
        assert "Source image changed" in result.failed[0][2]
        assert not result.regenerated
        assert stored(rendition).file.name == rendition.file.name
        assert repair_storage.listdir("images")[1] == []
    else:
        assert not result.incomplete
        with stored(rendition).file.open("rb") as stream, Image.open(stream) as pixels:
            rgb = pixels.convert("RGB")
            assert rgb.getpixel((0, 10)) == (255, 0, 0)
            expected_right = (255, 0, 0) if spec.startswith("fill") else (0, 0, 255)
            assert rgb.getpixel((rgb.width - 1, 10)) == expected_right


def test_empty_rendition_filename_is_repaired_without_probing_storage(monkeypatch):
    image = make_image("empty-rendition")
    rendition = make_rendition(image)
    remove_file(rendition)
    type(rendition).objects.filter(pk=rendition.pk).update(file="")
    storage = rendition.file.storage
    original_exists = storage.exists
    probed_names = []

    def exists(name):
        probed_names.append(name)
        if not name:
            raise ValueError("storage requires a filename")
        return original_exists(name)

    monkeypatch.setattr(storage, "exists", exists)
    result = repair.regenerate_renditions_for_image(image)

    assert [row.pk for row in result.regenerated] == [rendition.pk]
    assert not result.incomplete
    assert "" not in probed_names
    replacement = stored(rendition)
    with replacement.file.open("rb") as stream:
        assert stream.read(8) == b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("short", [False, True], ids=["missing", "short"])
def test_repair_refuses_incomplete_storage_publication_and_continues(monkeypatch, repair_storage, short):
    from django.core.files.base import ContentFile

    image, first = missing_legacy_rendition()
    second = make_rendition(image, "width-50")
    remove_file(second)
    originals = {r.pk: (r.file.name, r.width, r.height) for r in (first, second)}
    save = repair_storage.save
    allocated = []

    def acknowledge(name, content, max_length=None):
        if allocated:
            return save(name, content, max_length=max_length)
        allocated.append(name)
        if short:
            return save(name, ContentFile(b"short"), max_length=max_length)
        return name

    monkeypatch.setattr(repair_storage, "save", acknowledge)
    result = repair.regenerate_renditions_for_image(image)

    [(failed_pk, old_name, reason)] = result.failed
    assert old_name == originals[failed_pk][0]
    assert ("size" if short else "missing") in reason
    fresh = type(first).objects.get(pk=failed_pk)
    assert (fresh.file.name, fresh.width, fresh.height) == originals[failed_pk]
    assert len(result.regenerated) == 1 and result.regenerated[0].pk != failed_pk
    assert file_exists(result.regenerated[0])
    assert not repair_storage.exists(allocated[0])


@pytest.mark.parametrize("damaged", [True, False], ids=["same-length-corruption", "matching-without-size"])
def test_repair_verifies_storage_readback(monkeypatch, repair_storage, damaged):
    from django.core.files.base import ContentFile

    image, rendition = missing_legacy_rendition()
    original = rendition.file.name
    save = repair_storage.save
    allocated = []

    def acknowledge(name, content, max_length=None):
        payload = content.read()
        output = bytes([payload[0] ^ 1]) + payload[1:] if damaged else payload
        allocated.append(save(name, ContentFile(output), max_length=max_length))
        return allocated[0]

    def unsupported_size(name):
        raise NotImplementedError

    monkeypatch.setattr(repair_storage, "save", acknowledge)
    if not damaged:
        monkeypatch.setattr(repair_storage, "size", unsupported_size)

    result = repair.regenerate_renditions_for_image(image)

    [replacement] = allocated
    if damaged:
        assert stored(rendition).file.name == original
        assert not result.regenerated
        assert "content does not match" in result.failed[0][2]
        assert not repair_storage.exists(replacement)
    else:
        assert [r.pk for r in result.regenerated] == [rendition.pk]
        assert not result.incomplete
        assert stored(rendition).file.name == replacement
        assert repair_storage.exists(replacement)


@pytest.mark.parametrize("size_available", [False, True], ids=["no-size", "stale-size"])
def test_repair_bounds_oversized_storage_readback(monkeypatch, repair_storage, size_available):
    image, rendition = missing_legacy_rendition()
    original = rendition.file.name
    save = repair_storage.save
    open_file = repair_storage.open
    allocated = []
    bytes_read = 0

    def acknowledge(name, content, max_length=None):
        allocated.append((save(name, content, max_length=max_length), content.size))
        return allocated[0][0]

    def size(name):
        if not size_available:
            raise NotImplementedError
        return allocated[0][1]

    class GrowingFile(io.BytesIO):
        def read(self, size=-1):
            nonlocal bytes_read
            chunk = super().read(size)
            bytes_read += len(chunk)
            return chunk

    def open_oversized(name, mode="rb"):
        with open_file(name, mode) as published:
            return GrowingFile(published.read() + b"x" * (128 * 1024))

    monkeypatch.setattr(repair_storage, "save", acknowledge)
    monkeypatch.setattr(repair_storage, "size", size)
    monkeypatch.setattr(repair_storage, "open", open_oversized)

    result = repair.regenerate_renditions_for_image(image)

    [(replacement, generated_size)] = allocated
    assert bytes_read == generated_size + 1
    assert not result.regenerated
    assert result.failed and "size" in result.failed[0][2]
    assert stored(rendition).file.name == original
    assert not repair_storage.exists(replacement)


def test_failed_regeneration_keeps_the_row_for_a_retry(monkeypatch):
    image = make_image("broken")
    rendition = make_rendition(image)
    remove_file(rendition)
    before = (rendition.pk, rendition.file.name, rendition.filter_spec, rendition.width, rendition.height)

    def fail(self, filter, **kwargs):
        raise RuntimeError("source image unavailable")

    monkeypatch.setattr(get_image_model(), "generate_rendition_file", fail)
    result = repair.regenerate_renditions_for_image(image)

    assert result.regenerated == [] and result.unknown == []
    assert result.failed == [
        (rendition.pk, before[1], "regeneration failed: RuntimeError('source image unavailable')")
    ]
    fresh = stored(rendition)
    assert (fresh.pk, fresh.file.name, fresh.filter_spec, fresh.width, fresh.height) == before

    monkeypatch.undo()
    retry = repair.regenerate_renditions_for_image(image)

    assert [r.pk for r in retry.regenerated] == [rendition.pk]
    assert file_exists(rendition)


def run_command(*args):
    stdout, stderr = io.StringIO(), io.StringIO()
    call_command("regenerate_broken_renditions", *args, stdout=stdout, stderr=stderr)
    return stdout.getvalue(), stderr.getvalue()


def test_command_repairs_every_post_of_every_requested_blog(site_root):
    first = site_root.add_child(instance=Blog(title="First", slug="first"))
    second = site_root.add_child(instance=Blog(title="Second", slug="second"))
    ignored = site_root.add_child(instance=Blog(title="Ignored", slug="ignored"))
    renditions = []
    for index in range(3):
        rendition = make_rendition(make_image(f"first-{index}"))
        renditions.append(rendition)
        make_post(first, f"first-post-{index}", images=[rendition.image])
    gallery_rendition = make_rendition(make_image("gallery"))
    make_post(first, "first-gallery-post", gallery_images=[gallery_rendition.image])
    second_rendition = make_rendition(make_image("second"))
    make_post(second, "second-post", images=[second_rendition.image])
    ignored_rendition = make_rendition(make_image("ignored"))
    make_post(ignored, "ignored-post", images=[ignored_rendition.image])
    for rendition in [*renditions, gallery_rendition, second_rendition, ignored_rendition]:
        remove_file(rendition)

    stdout, stderr = run_command("first", "second")

    assert all(file_exists(r) for r in [*renditions, gallery_rendition, second_rendition])
    assert not file_exists(ignored_rendition)
    assert "Blog first: checked 4 posts, regenerated 4, unknown 0, failed 0" in stdout
    assert "Blog second: checked 1 posts, regenerated 1, unknown 0, failed 0" in stdout
    assert "generated renditions: 5" in stdout
    assert stderr == ""


def test_command_limit_restricts_posts_per_blog_explicitly(site_root):
    blog = site_root.add_child(instance=Blog(title="Limited", slug="limited"))
    renditions = []
    for index in range(3):
        rendition = make_rendition(make_image(f"limited-{index}"))
        renditions.append(rendition)
        make_post(blog, f"limited-post-{index}", images=[rendition.image])
        remove_file(rendition)

    stdout, _ = run_command("limited", "--limit", "2")

    assert "Blog limited: checked 2 posts, regenerated 2" in stdout
    assert sum(file_exists(r) for r in renditions) == 2


def test_command_succeeds_for_an_empty_blog(site_root):
    site_root.add_child(instance=Blog(title="Empty", slug="empty"))

    stdout, stderr = run_command("empty")

    assert "Blog empty: checked 0 posts, regenerated 0, unknown 0, failed 0" in stdout
    assert "generated renditions: 0" in stdout


def test_command_rejects_unknown_blog_before_changing_anything(site_root, monkeypatch):
    blog = site_root.add_child(instance=Blog(title="Known", slug="known"))
    rendition = make_rendition(make_image("known"))
    make_post(blog, "known-post", images=[rendition.image])
    remove_file(rendition)

    monkeypatch.setattr(Post.objects, "descendant_of", lambda *args: pytest.fail("archive was scanned"))
    with pytest.raises(CommandError, match="'nope' does not exist"):
        run_command("known", "known", "nope")

    assert not file_exists(rendition)


def test_command_rejects_ambiguous_blog_before_checking_storage(site_root, monkeypatch):
    other_root = Page.get_first_root_node().add_child(instance=Page(title="Other", slug="other-repair-home"))
    Site.objects.create(hostname="repair-one.example", root_page=site_root)
    Site.objects.create(hostname="repair-two.example", root_page=other_root)
    first = site_root.add_child(instance=Blog(title="First duplicate", slug="duplicate"))
    second = other_root.add_child(instance=Blog(title="Second duplicate", slug="duplicate"))
    known = site_root.add_child(instance=Blog(title="Known", slug="known"))
    rendition = make_rendition(make_image("known-ambiguous"))
    make_post(known, "known-post", images=[rendition.image])
    monkeypatch.setattr(rendition.file.storage, "exists", lambda *args: pytest.fail("storage was checked"))

    with pytest.raises(CommandError, match="Blog slug 'duplicate' is ambiguous") as error:
        run_command("known", "duplicate")

    for blog in (first, second):
        assert f"page {blog.pk} ({blog.url_path})" in str(error.value)


@pytest.mark.parametrize("limit", ["0", "-1"])
def test_command_rejects_non_positive_limit(site_root, limit):
    site_root.add_child(instance=Blog(title="Any", slug="any"))

    with pytest.raises(CommandError, match="--limit"):
        run_command("any", "--limit", limit)


def test_command_reports_unchecked_renditions_and_fails(site_root, monkeypatch, forbid_regeneration):
    blog = site_root.add_child(instance=Blog(title="Flaky", slug="flaky"))
    rendition = make_rendition(make_image("flaky"))
    make_post(blog, "flaky-post", images=[rendition.image])

    def exists(name):
        raise StorageError(503)

    monkeypatch.setattr(rendition.file.storage, "exists", exists)
    forbid_regeneration()
    stdout, stderr = io.StringIO(), io.StringIO()

    with pytest.raises(CommandError, match="1 renditions could not be checked and 0 could not be regenerated"):
        call_command("regenerate_broken_renditions", "flaky", stdout=stdout, stderr=stderr)

    assert "Blog flaky: checked 1 posts, regenerated 0, unknown 1, failed 0" in stdout.getvalue()
    assert f"rendition {rendition.pk}" in stderr.getvalue() and "left unchanged" in stderr.getvalue()


@pytest.fixture
def repair_storage(monkeypatch, tmp_path):
    from django.core.files.storage import FileSystemStorage

    storage = FileSystemStorage(location=tmp_path)
    field = get_image_model().get_rendition_model()._meta.get_field("file")
    monkeypatch.setattr(field, "storage", storage)
    return storage


def failed_row_save(monkeypatch, rendition, storage):
    """Let the real FileField write, then fail the database write boundary."""
    from django.db import DatabaseError

    allocated = []
    save = storage.save

    def record_save(*args, **kwargs):
        name = save(*args, **kwargs)
        allocated.append(name)
        return name

    def fail(*args, **kwargs):
        assert allocated and storage.exists(allocated[-1])
        raise DatabaseError("row write failed")

    monkeypatch.setattr(storage, "save", record_save)
    monkeypatch.setattr(type(rendition), "_save_table", fail)
    return allocated


def missing_legacy_rendition():
    image = make_image("save-failure")
    rendition = make_rendition(image)
    remove_file(rendition)
    type(rendition).objects.filter(pk=rendition.pk).update(file="images/legacy-missing.png")
    return image, stored(rendition)


def test_failed_row_save_removes_only_owned_output_and_retry_attaches_one(monkeypatch, repair_storage):
    from django.core.files.base import ContentFile

    image, rendition = missing_legacy_rendition()
    before = (rendition.file.name, rendition.width, rendition.height)
    survivor = repair_storage.save("images/existing.png", ContentFile(b"existing"))
    allocated = failed_row_save(monkeypatch, rendition, repair_storage)

    result = repair.regenerate_renditions_for_image(image)

    assert len(allocated) == 1
    assert not repair_storage.exists(allocated[0])
    assert repair_storage.open(survivor).read() == b"existing"
    fresh = stored(rendition)
    assert (fresh.file.name, fresh.width, fresh.height) == before
    assert not result.regenerated and "row write failed" in result.failed[0][2]
    monkeypatch.undo()
    # Reinstall the temporary backend after undoing the fault injection.
    monkeypatch.setattr(type(rendition)._meta.get_field("file"), "storage", repair_storage)
    retry = repair.regenerate_renditions_for_image(image)
    assert [r.pk for r in retry.regenerated] == [rendition.pk]
    assert image.renditions.count() == 1
    assert file_exists(rendition)


def test_failed_row_save_preserves_output_referenced_by_another_row(monkeypatch, repair_storage):
    image, rendition = missing_legacy_rendition()
    other = make_rendition(make_image("shared-output"))
    allocated = failed_row_save(monkeypatch, rendition, repair_storage)
    save = repair_storage.save

    def share(*args, **kwargs):
        name = save(*args, **kwargs)
        type(other).objects.filter(pk=other.pk).update(file=name)
        return name

    monkeypatch.setattr(repair_storage, "save", share)
    result = repair.regenerate_renditions_for_image(image)

    assert allocated and stored(other).file.name == allocated[0]
    assert repair_storage.exists(allocated[0])
    assert stored(rendition).file.name == "images/legacy-missing.png"
    assert "row write failed" in result.failed[0][2]


def test_failed_row_save_never_deletes_a_preexisting_returned_name(monkeypatch, repair_storage):
    from django.core.files.base import ContentFile

    image, rendition = missing_legacy_rendition()
    with image.generate_rendition_file(rendition.filter) as generated:
        generated.seek(0)
        existing_bytes = generated.read()
    existing = repair_storage.save("images/preexisting.png", ContentFile(existing_bytes))
    allocated = failed_row_save(monkeypatch, rendition, repair_storage)

    def reuse(*args, **kwargs):
        allocated.append(existing)
        return existing

    monkeypatch.setattr(repair_storage, "save", reuse)
    result = repair.regenerate_renditions_for_image(image)

    assert allocated == [existing]
    assert repair_storage.open(existing).read() == existing_bytes
    assert "row write failed" in result.failed[0][2]
    assert existing in result.failed[0][2]  # Recovery location when ownership cannot be proven.


def test_cleanup_failure_preserves_primary_error_and_reports_recovery(monkeypatch, repair_storage):
    image, rendition = missing_legacy_rendition()
    allocated = failed_row_save(monkeypatch, rendition, repair_storage)

    def fail_delete(name):
        raise OSError("cleanup unavailable")

    monkeypatch.setattr(repair_storage, "delete", fail_delete)
    result = repair.regenerate_renditions_for_image(image)

    assert allocated and repair_storage.exists(allocated[0])
    assert "row write failed" in result.failed[0][2]
    assert "cleanup unavailable" in result.failed[0][2]
    assert allocated[0] in result.failed[0][2]
    assert stored(rendition).file.name == "images/legacy-missing.png"


def test_failed_save_after_database_write_rolls_back_the_old_row(monkeypatch, repair_storage):
    image, rendition = missing_legacy_rendition()
    save = type(rendition).save
    calls = []

    def save_then_fail(self, *args, **kwargs):
        save(self, *args, **kwargs)
        calls.append(self.file.name)
        raise RuntimeError("post-save failure")

    monkeypatch.setattr(type(rendition), "save", save_then_fail)
    result = repair.regenerate_renditions_for_image(image)

    assert len(calls) == 1
    assert stored(rendition).file.name == "images/legacy-missing.png"
    assert not repair_storage.exists(calls[0])
    assert "post-save failure" in result.failed[0][2]


def test_reference_check_failure_retains_output_for_recovery(monkeypatch, repair_storage):
    from django.db.models import QuerySet

    image, rendition = missing_legacy_rendition()
    allocated = failed_row_save(monkeypatch, rendition, repair_storage)
    exists = QuerySet.exists
    checked = []

    def fail_check(self):
        if self.model is type(rendition) and allocated:
            checked.append(True)
            raise RuntimeError("reference check unavailable")
        return exists(self)

    monkeypatch.setattr(QuerySet, "exists", fail_check)
    result = repair.regenerate_renditions_for_image(image)

    assert checked == [True]
    assert repair_storage.exists(allocated[0])
    assert "row write failed" in result.failed[0][2]
    assert "reference check unavailable" in result.failed[0][2]
    assert allocated[0] in result.failed[0][2]


def test_repair_refuses_a_row_replaced_during_generation(monkeypatch, repair_storage):
    from django.core.files.base import ContentFile

    image, rendition = missing_legacy_rendition()
    external = repair_storage.save("images/current.png", ContentFile(b"current owner"))
    save = repair_storage.save
    allocated = []

    def competing_attachment(*args, **kwargs):
        name = save(*args, **kwargs)
        allocated.append(name)
        type(rendition).objects.filter(pk=rendition.pk).update(file=external, width=333)
        return name

    monkeypatch.setattr(repair_storage, "save", competing_attachment)
    result = repair.regenerate_renditions_for_image(image)
    assert stored(rendition).file.name == external
    assert stored(rendition).width == 333
    assert repair_storage.open(external).read() == b"current owner"
    assert len(result.failed) == 1 and "changed" in result.failed[0][2]
    assert allocated and not repair_storage.exists(allocated[0])


@pytest.mark.parametrize("restored", [True, False], ids=["restored", "unknown"])
def test_repair_rechecks_original_file_after_rendering(monkeypatch, repair_storage, restored):
    from django.core.files.base import ContentFile

    image, rendition = missing_legacy_rendition()
    original = rendition.file.name
    save, exists = repair_storage.save, repair_storage.exists
    allocated = []

    def write_replacement(*args, **kwargs):
        allocated.append(save(*args, **kwargs))
        if restored:
            assert save(original, ContentFile(b"restored original")) == original
        return allocated[0]

    def check_file(name):
        if name == original and allocated and not restored:
            raise StorageError(503)
        return exists(name)

    monkeypatch.setattr(repair_storage, "save", write_replacement)
    monkeypatch.setattr(repair_storage, "exists", check_file)

    result = repair.regenerate_renditions_for_image(image)

    assert stored(rendition).file.name == original
    assert not result.regenerated
    assert len(allocated) == 1 and not exists(allocated[0])
    if restored:
        assert not result.unknown and "reappeared" in result.failed[0][2]
        with repair_storage.open(original) as file:
            assert file.read() == b"restored original"
    else:
        assert not result.failed and "storage answered 503" in result.unknown[0][2]
        assert not exists(original)


def test_two_repairs_keep_the_winner_and_compensate_the_loser(monkeypatch, repair_storage):
    image, rendition = missing_legacy_rendition()
    save = repair_storage.save
    allocated = []
    nested = []

    def interleave(*args, **kwargs):
        name = save(*args, **kwargs)
        allocated.append(name)
        if len(allocated) == 1:
            nested.append(repair.regenerate_renditions_for_image(image))
        return name

    monkeypatch.setattr(repair_storage, "save", interleave)
    result = repair.regenerate_renditions_for_image(image)
    assert len(nested[0].regenerated) == 1
    assert len(result.failed) == 1 and "changed" in result.failed[0][2]
    assert stored(rendition).file.name == allocated[1]
    assert repair_storage.exists(allocated[1])
    assert not repair_storage.exists(allocated[0])


@pytest.mark.parametrize("entry_point", ["image", "command"])
def test_repair_requires_autocommit_before_writing_files(monkeypatch, repair_storage, site_root, entry_point):
    image, rendition = missing_legacy_rendition()
    blog = site_root.add_child(instance=Blog(title="Autocommit", slug="autocommit"))
    make_post(blog, "autocommit-post", images=[image])
    type(rendition).objects.filter(pk=rendition.pk).update(width=1, height=1)
    written = []
    purged = []
    save = repair_storage.save

    def record_save(*args, **kwargs):
        name = save(*args, **kwargs)
        written.append(name)
        return name

    def purge(self):
        fresh = stored(self)
        purged.append((transaction.get_autocommit(), fresh.file.name, fresh.width, fresh.height))

    monkeypatch.setattr(repair_storage, "save", record_save)
    monkeypatch.setattr(type(rendition), "purge_from_cache", purge)

    assert transaction.get_autocommit()
    with transaction.atomic(), pytest.raises(CommandError, match="requires autocommit"):
        if entry_point == "command":
            run_command(blog.slug)
        else:
            repair.regenerate_renditions_for_image(image)

    assert written == purged == []
    fresh = stored(rendition)
    assert (fresh.file.name, fresh.width, fresh.height) == (rendition.file.name, 1, 1)

    stdout, stderr = run_command(blog.slug)
    assert "generated renditions: 1" in stdout
    assert stderr == ""
    [replacement] = written
    fresh = stored(rendition)
    assert fresh.file.name == replacement
    assert fresh.width > 1 and fresh.height > 1
    assert repair_storage.exists(replacement)
    assert purged == [(True, replacement, fresh.width, fresh.height)]


def test_cache_failure_keeps_committed_repairs_and_continues(monkeypatch, repair_storage):
    image = make_image("purge-failure")
    first = make_rendition(image)
    second = make_rendition(image, "width-50")
    for rendition in (first, second):
        remove_file(rendition)
    purge = type(first).purge_from_cache

    def fail_first(self):
        if self.pk == first.pk:
            raise RuntimeError("cache unavailable")
        purge(self)

    monkeypatch.setattr(type(first), "purge_from_cache", fail_first)
    result = repair.regenerate_renditions_for_image(image)
    assert {r.pk for r in result.regenerated} == {first.pk, second.pk}
    assert file_exists(first) and file_exists(second)
    assert result.incomplete and not result.failed
    assert result.cache_pending[0][:2] == ("default", first.pk)
    repaired_name = stored(first).file.name
    monkeypatch.setattr(type(first), "purge_from_cache", purge)
    monkeypatch.setattr(
        get_image_model(), "generate_rendition_file", lambda *a, **k: pytest.fail("purge must not regenerate")
    )
    run_command("--retry-cache-purge", str(first.pk), "--database", "default")
    assert stored(first).file.name == repaired_name


def test_cache_purge_retry_batches_rows_and_preserves_input_order(
    monkeypatch, forbid_regeneration, django_assert_num_queries
):
    image = make_image("purge-mixed")
    deleted = make_rendition(image)
    deleted_id = deleted.pk
    deleted.delete()
    first_failure = make_rendition(image, "width-50")
    successful = make_rendition(image, "width-25")
    other_failure = make_rendition(image, "width-75")
    out_of_range = 1 << 64
    failures = [other_failure.pk, first_failure.pk]
    purged = []

    def purge(rendition):
        assert rendition.image.title == image.title
        purged.append(rendition.pk)
        if rendition.pk in failures:
            raise RuntimeError("cache unavailable")

    monkeypatch.setattr(type(successful), "purge_from_cache", purge)
    monkeypatch.setattr(repair, "CACHE_PURGE_BATCH_SIZE", 3)
    forbid_regeneration()
    stderr = io.StringIO()
    with django_assert_num_queries(2), pytest.raises(CommandError) as error:
        call_command(
            "regenerate_broken_renditions",
            "--retry-cache-purge",
            *map(str, [other_failure.pk, successful.pk, deleted_id, other_failure.pk, out_of_range, first_failure.pk]),
            "--database",
            "default",
            stderr=stderr,
        )

    assert purged == [other_failure.pk, successful.pk, first_failure.pk]
    assert stderr.getvalue().splitlines() == [
        f"rendition {other_failure.pk} on database 'default': cache purge failed: RuntimeError('cache unavailable')",
        f"rendition {deleted_id} on database 'default': row no longer exists; skipped",
        f"rendition {out_of_range} on database 'default': row no longer exists; skipped",
        f"rendition {first_failure.pk} on database 'default': cache purge failed: RuntimeError('cache unavailable')",
    ]
    retry_ids = " ".join(map(str, failures))
    assert str(error.value) == f"Retry with --retry-cache-purge {retry_ids} --database=default"
    _, skipped = run_command("--retry-cache-purge", str(deleted_id), "--database", "default")
    assert "row no longer exists; skipped" in skipped


@pytest.mark.django_db(databases=["default", "legacy"])
def test_cache_purge_retry_only_loads_the_explicit_alias(forbid_regeneration):
    default = make_rendition(make_image("default-alias"))
    collection = Collection.get_first_root_node()
    Collection.objects.using("legacy").create(
        pk=collection.pk, name=collection.name, path=collection.path, depth=collection.depth
    )
    image_model = get_image_model()
    legacy_image = image_model.objects.using("legacy").create(
        title="legacy-alias", file=get_test_image_file(filename="legacy-alias.png"), collection_id=collection.pk
    )
    legacy_image.file_hash = "a" * 40
    legacy_image.save(using="legacy", update_fields=["file_hash"])
    model = type(default)
    legacy = model.objects.using("legacy").create(
        pk=default.pk,
        image=legacy_image,
        file="images/legacy-alias.png",
        filter_spec=default.filter_spec,
        focal_point_key=default.focal_point_key,
        width=default.width,
        height=default.height,
    )
    default_key, legacy_key = default.get_cache_key(), legacy.get_cache_key()
    assert default_key != legacy_key
    cache = default.cache_backend
    cache.set_many({default_key: "default rendition", legacy_key: "legacy rendition"})
    forbid_regeneration()

    stdout, stderr = run_command("--retry-cache-purge", str(default.pk), str(default.pk), "--database", "legacy")

    assert cache.get_many([default_key, legacy_key]) == {default_key: "default rendition"}
    assert "no rendition files were generated" in stdout
    assert stderr == ""


@pytest.mark.parametrize(
    "args, message",
    [
        (("--retry-cache-purge", "1"), "requires the reported --database"),
        (("--retry-cache-purge", "1", "--database", "missing"), "Unknown database alias"),
        (("some-blog", "--database", "default"), "--database requires --retry-cache-purge"),
    ],
)
def test_cache_purge_rejects_invalid_alias_usage(args, message, django_assert_num_queries):
    with django_assert_num_queries(0), pytest.raises(CommandError, match=message):
        run_command(*args)


def test_command_reports_cache_pending_separately(site_root, monkeypatch):
    blog = site_root.add_child(instance=Blog(title="Purge", slug="purge"))
    rendition = make_rendition(make_image("pending"))
    make_post(blog, "post-pending", images=[rendition.image])
    remove_file(rendition)

    def fail(self):
        raise RuntimeError("cache unavailable")

    monkeypatch.setattr(type(rendition), "purge_from_cache", fail)
    stdout, stderr = io.StringIO(), io.StringIO()
    with pytest.raises(CommandError, match="cache purge"):
        call_command("regenerate_broken_renditions", "purge", stdout=stdout, stderr=stderr)
    assert file_exists(rendition)
    assert "generated renditions: 1" in stdout.getvalue()
    assert f"--retry-cache-purge {rendition.pk} --database=default" in stderr.getvalue()


def test_command_reports_completed_image_when_interrupted_in_the_same_post(site_root, monkeypatch):
    blog = site_root.add_child(instance=Blog(title="Interrupted", slug="interrupted"))
    first = make_rendition(make_image("completed"))
    second = make_rendition(make_image("interrupted"))
    make_post(blog, "interrupted-post", images=[first.image], gallery_images=[second.image])
    for rendition in (first, second):
        remove_file(rendition)

    image_model = get_image_model()
    generate = image_model.generate_rendition_file
    interruption = KeyboardInterrupt()

    def interrupt_second(self, *args, **kwargs):
        if self.pk == second.image_id:
            raise interruption
        return generate(self, *args, **kwargs)

    def fail_purge(self):
        raise RuntimeError("cache unavailable")

    monkeypatch.setattr(image_model, "generate_rendition_file", interrupt_second)
    monkeypatch.setattr(type(first), "purge_from_cache", fail_purge)
    stdout, stderr = io.StringIO(), io.StringIO()
    with pytest.raises(KeyboardInterrupt) as error:
        call_command("regenerate_broken_renditions", blog.slug, stdout=stdout, stderr=stderr)

    assert error.value is interruption
    assert file_exists(first)
    assert stored(second).file.name == second.file.name
    assert not file_exists(second)
    assert f"--retry-cache-purge {first.pk} --database=default" in stderr.getvalue()
    assert "Repair interrupted after checking 1 images: regenerated 1, unknown 0, failed 0, cache purge pending 1" in (
        stderr.getvalue()
    )


def test_command_reports_committed_rendition_when_interrupted_within_an_image(site_root, monkeypatch):
    blog = site_root.add_child(instance=Blog(title="Mid image", slug="mid-image"))
    image = make_image("mid-image")
    renditions = [make_rendition(image, "width-100"), make_rendition(image, "width-50")]
    make_post(blog, "mid-image-post", images=[image])
    for rendition in renditions:
        remove_file(rendition)

    image_model = get_image_model()
    generate = image_model.generate_rendition_file
    interruption = KeyboardInterrupt()
    calls = []

    def interrupt_second(self, *args, **kwargs):
        calls.append(self.pk)
        if len(calls) == 2:
            raise interruption
        return generate(self, *args, **kwargs)

    def fail_purge(self):
        raise RuntimeError("cache unavailable")

    monkeypatch.setattr(image_model, "generate_rendition_file", interrupt_second)
    monkeypatch.setattr(type(renditions[0]), "purge_from_cache", fail_purge)
    stdout, stderr = io.StringIO(), io.StringIO()
    with pytest.raises(KeyboardInterrupt) as error:
        call_command("regenerate_broken_renditions", blog.slug, stdout=stdout, stderr=stderr)

    assert error.value is interruption
    assert not hasattr(error.value, "partial_repair_result")
    [repaired] = [rendition for rendition in renditions if file_exists(rendition)]
    assert f"--retry-cache-purge {repaired.pk} --database=default" in stderr.getvalue()
    assert "Repair interrupted after checking 0 images: regenerated 1, unknown 0, failed 0, cache purge pending 1" in (
        stderr.getvalue()
    )


@pytest.mark.parametrize("phase", ["readback", "row-save"])
def test_command_retires_owned_stage_on_precommit_interruption(site_root, monkeypatch, repair_storage, phase):
    blog = site_root.add_child(instance=Blog(title="Staged repair", slug="staged-repair"))
    image, rendition = missing_legacy_rendition()
    make_post(blog, "staged-repair-post", images=[image])
    original = rendition.file.name
    interruption = KeyboardInterrupt()
    allocated = []
    store = repair_storage.save
    save_row = type(rendition).save

    def record_stage(*args, **kwargs):
        name = store(*args, **kwargs)
        allocated.append(name)
        return name

    def interrupt_readback(name, mode="rb"):
        assert [name] == allocated
        assert repair_storage.exists(name)
        raise interruption

    def interrupt_attachment(self, *args, **kwargs):
        save_row(self, *args, **kwargs)
        assert [self.file.name] == allocated
        assert stored(rendition).file.name == self.file.name
        raise interruption

    monkeypatch.setattr(repair_storage, "save", record_stage)
    if phase == "readback":
        monkeypatch.setattr(repair_storage, "open", interrupt_readback)
    else:
        monkeypatch.setattr(type(rendition), "save", interrupt_attachment)
    stdout, stderr = io.StringIO(), io.StringIO()
    with pytest.raises(KeyboardInterrupt) as error:
        call_command("regenerate_broken_renditions", blog.slug, stdout=stdout, stderr=stderr)

    assert error.value is interruption
    [replacement] = allocated
    assert stored(rendition).file.name == original
    assert not repair_storage.exists(replacement)
    assert "Repair interrupted after checking 0 images: regenerated 0, unknown 0, failed 0, cache purge pending 0" in (
        stderr.getvalue()
    )


@pytest.mark.parametrize("database_after_interrupt", ["available", "broken"])
def test_command_reports_committed_rendition_when_interrupted_during_cache_purge(
    site_root, monkeypatch, database_after_interrupt
):
    blog = site_root.add_child(instance=Blog(title="Purge interrupted", slug="purge-interrupted"))
    rendition = make_rendition(make_image("purge-interrupted"))
    make_post(blog, "purge-interrupted-post", images=[rendition.image])
    remove_file(rendition)
    interruption = KeyboardInterrupt()

    def broken_query(self):
        raise RuntimeError("connection lost after interrupt")

    def interrupt_purge(self):
        if database_after_interrupt == "broken":
            monkeypatch.setattr(QuerySet, "exists", broken_query)
        raise interruption

    monkeypatch.setattr(type(rendition), "purge_from_cache", interrupt_purge)
    stdout, stderr = io.StringIO(), io.StringIO()
    with pytest.raises(KeyboardInterrupt) as error:
        call_command("regenerate_broken_renditions", blog.slug, stdout=stdout, stderr=stderr)

    assert error.value is interruption
    assert file_exists(rendition)
    assert f"--retry-cache-purge {rendition.pk} --database=default" in stderr.getvalue()
    assert "cache purge interrupted" in stderr.getvalue()
    assert "cleanup failed" not in stderr.getvalue()
    assert "Repair interrupted after checking 0 images: regenerated 1, unknown 0, failed 0, cache purge pending 1" in (
        stderr.getvalue()
    )


def test_command_reports_each_post_before_releasing_its_repair_result(site_root, monkeypatch):
    blogs = []
    for slug in ("first-repairs", "second-repairs"):
        blog = site_root.add_child(instance=Blog(title=slug, slug=slug))
        blogs.append(blog)
        for index in range(8):
            make_post(blog, f"post-{index}")

    rendition_type = get_image_model().get_rendition_model()
    stdout, stderr = io.StringIO(), io.StringIO()
    repaired = {}

    def repair_post(post, seen_images):
        gc.collect()  # A rendition and its FieldFile reference each other.
        for pk, reference in repaired.items():
            assert reference() is None
            assert f"--retry-cache-purge {pk} --database=default" in stderr.getvalue()
        rendition = rendition_type(pk=post.pk)
        repaired[post.pk] = weakref.ref(rendition)
        yield repair.RepairResult(
            regenerated=[rendition],
            unknown=[(post.pk, "unchecked.png", "storage unavailable")],
            failed=[(post.pk, "missing.png", "generation failed")],
            cache_pending=[("default", post.pk, "replacement.png", "cache unavailable")],
        )

    monkeypatch.setattr(repair, "_iter_post_repairs", repair_post)
    with pytest.raises(
        CommandError,
        match="16 renditions could not be checked and 16 could not be regenerated.*16 committed repairs",
    ):
        call_command("regenerate_broken_renditions", *(blog.slug for blog in blogs), stdout=stdout, stderr=stderr)

    gc.collect()
    assert len(repaired) == 16
    assert all(reference() is None for reference in repaired.values())
    for blog in blogs:
        assert f"Blog {blog.slug}: checked 8 posts, regenerated 8, unknown 8, failed 8" in stdout.getvalue()
    assert "generated renditions: 16" in stdout.getvalue()
    assert stderr.getvalue().count("left unchanged:") == 32
    assert stderr.getvalue().count("cache purge pending:") == 16


def test_command_batches_relationship_queries_and_checks_shared_images_once(
    site_root, monkeypatch, django_assert_max_num_queries
):
    first = site_root.add_child(instance=Blog(title="Shared first", slug="shared-first"))
    second = site_root.add_child(instance=Blog(title="Shared second", slug="shared-second"))
    image = make_image("shared")
    renditions = [make_rendition(image, f"width-{width}") for width in range(1, 21)]
    distinct = make_rendition(make_image("distinct"))
    gallery = Gallery.objects.create()
    gallery.images.add(image, distinct.image)
    for blog in (first, second):
        for index in range(6):
            post = make_post(blog, f"{blog.slug}-post-{index}", images=[image])
            post.galleries.add(gallery)

    storage = distinct.file.storage
    exists = storage.exists
    checked = []

    def count_exists(name):
        checked.append(name)
        return exists(name)

    monkeypatch.setattr(storage, "exists", count_exists)
    scanned = []
    queryset_type = type(Post.objects.all())
    iterator = queryset_type.iterator

    def record_posts(self, *args, **kwargs):
        for post in iterator(self, *args, **kwargs):
            if self.model is Post:
                scanned.append(post.slug)
            yield post

    monkeypatch.setattr(queryset_type, "iterator", record_posts)
    # Three slug lookups, two archive scans with three prefetches each, and two rendition queries.
    for limit in (1, 6):
        checked.clear()
        scanned.clear()
        with django_assert_max_num_queries(13):
            stdout, stderr = run_command("shared-second", "shared-first", "shared-second", "--limit", str(limit))
        assert scanned == [
            f"{blog.slug}-post-{index}" for blog in (second, first) for index in reversed(range(6 - limit, 6))
        ]
        assert Counter(checked) == Counter({r.file.name: 1 for r in [*renditions, distinct]})
        assert stdout.count(f"Blog shared-second: checked {limit} posts") == 1
        assert stdout.count(f"Blog shared-first: checked {limit} posts") == 1
        assert "checked images: 2" in stdout
        assert "generated renditions: 0" in stdout
        assert stderr == ""


@pytest.mark.django_db(databases=["default", "legacy"], transaction=True)
def test_command_repairs_writer_renditions_and_never_touches_replica(settings, monkeypatch):
    from django.db import connections
    from django.test.utils import CaptureQueriesContext, override_settings

    class Route:
        def __init__(self, read, write):
            self.read = read
            self.write = write

        def db_for_read(self, model, **hints):
            return self.read

        def db_for_write(self, model, **hints):
            return self.write

    renditions = {}
    for alias in ("default", "legacy"):
        # Treebeard locks tree rows inside an atomic block on the default alias only,
        # so the legacy setup needs its own transaction on PostgreSQL.
        with override_settings(DATABASE_ROUTERS=[Route(alias, alias)]), transaction.atomic(using=alias):
            Locale.objects.get_or_create(language_code="en")
            if Collection.get_first_root_node() is None:
                Collection.add_root(instance=Collection(name="Root"))
            root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
            blog = root.add_child(instance=Blog(title="Routed", slug="routed"))
            image = make_image(f"source-{alias}")
            rendition = make_rendition(image)
            make_post(blog, f"post-{alias}", gallery_images=[image])
            remove_file(rendition)
            renditions[alias] = (rendition.pk, rendition.file.name)

    image_model = get_image_model()
    rendition_model = image_model.get_rendition_model()
    storage = rendition_model._meta.get_field("file").storage
    seen_sources, deleted = [], []
    generate, delete = image_model.generate_rendition_file, storage.delete

    def generate_from(self, *args, **kwargs):
        seen_sources.append((self._state.db, self.title))
        return generate(self, *args, **kwargs)

    def record_delete(name):
        deleted.append(name)
        return delete(name)

    def fail_purge(self):
        assert self._state.db == self.image._state.db == "legacy"
        raise RuntimeError("cache unavailable")

    monkeypatch.setattr(image_model, "generate_rendition_file", generate_from)
    monkeypatch.setattr(storage, "delete", record_delete)
    monkeypatch.setattr(rendition_model, "purge_from_cache", fail_purge)

    settings.DATABASE_ROUTERS = [Route("default", "legacy")]
    stdout, stderr = io.StringIO(), io.StringIO()
    with (
        CaptureQueriesContext(connections["default"]) as reads,
        pytest.raises(CommandError, match="cache purge pending"),
    ):
        call_command("regenerate_broken_renditions", "routed", stdout=stdout, stderr=stderr)

    replica_pk, replica_name = renditions["default"]
    writer_pk, writer_name = renditions["legacy"]
    assert not reads.captured_queries
    assert seen_sources == [("legacy", "source-legacy")]
    assert not deleted
    assert rendition_model.objects.using("default").get(pk=replica_pk).file.name == replica_name
    attached = rendition_model.objects.using("legacy").get(pk=writer_pk).file
    assert attached.name != writer_name and storage.exists(attached.name)
    assert f"--retry-cache-purge {writer_pk} --database=legacy" in stderr.getvalue()


@pytest.mark.parametrize("outcome", ["missing", "unknown", "failed", "cache_pending"])
def test_command_accounts_shared_image_outcome_once(site_root, monkeypatch, outcome):
    blog = site_root.add_child(instance=Blog(title="Shared outcome", slug="shared-outcome"))
    image = make_image("shared-outcome")
    rendition = make_rendition(image)
    for index in range(2):
        make_post(blog, f"shared-outcome-{index}", images=[image], gallery_images=[image])

    def fail(*args, **kwargs):
        raise RuntimeError("injected failure")

    if outcome == "unknown":
        monkeypatch.setattr(rendition.file.storage, "exists", fail)
    else:
        remove_file(rendition)
        if outcome == "failed":
            monkeypatch.setattr(get_image_model(), "generate_rendition_file", fail)
        elif outcome == "cache_pending":
            monkeypatch.setattr(type(rendition), "purge_from_cache", fail)

    stdout, stderr = io.StringIO(), io.StringIO()

    def invoke():
        call_command("regenerate_broken_renditions", blog.slug, stdout=stdout, stderr=stderr)

    if outcome == "missing":
        invoke()
        assert "generated renditions: 1" in stdout.getvalue()
        assert file_exists(rendition)
    else:
        with pytest.raises(CommandError) as error:
            invoke()
        if outcome == "cache_pending":
            assert "1 committed repairs have cache purge pending" in str(error.value)
            assert "generated renditions: 1" in stdout.getvalue()
            assert file_exists(rendition)
        else:
            expected = "1 renditions could not be checked" if outcome == "unknown" else "1 could not be regenerated"
            assert expected in str(error.value)
        assert stderr.getvalue().count(f"rendition {rendition.pk} (") == 1


def test_standalone_post_helper_deduplicates_overlap_but_rechecks_on_next_call(site_root, monkeypatch):
    blog = site_root.add_child(instance=Blog(title="Helper", slug="helper"))
    image = make_image("helper")
    rendition = make_rendition(image)
    post = make_post(blog, "helper-post", images=[image], gallery_images=[image])
    checked = []
    exists = rendition.file.storage.exists

    def count_exists(name):
        checked.append(name)
        return exists(name)

    monkeypatch.setattr(rendition.file.storage, "exists", count_exists)
    for _ in range(2):
        result = repair.regenerate_renditions_for_post(post)
        assert not result.incomplete
    assert checked == [rendition.file.name, rendition.file.name]


@pytest.mark.parametrize("denied", [False, True])
def test_check_only_counts_shared_renditions_per_blog_without_writes(
    site_root, monkeypatch, forbid_regeneration, denied
):
    first = site_root.add_child(instance=Blog(title="First check", slug="first-check"))
    second = site_root.add_child(instance=Blog(title="Second check", slug="second-check"))
    image = make_image("checked")
    present, missing, uncertain = (make_rendition(image, f"width-{n}") for n in (10, 20, 30))
    remove_file(missing)
    older = make_rendition(make_image("older"))
    for blog in (first, second):
        make_post(blog, f"{blog.slug}-older", images=[older.image])
        make_post(blog, f"{blog.slug}-newer", images=[image], gallery_images=[image])

    forbid_regeneration()

    def forbid_write(*args, **kwargs):
        pytest.fail("check-only wrote storage or invalidated the cache")

    storage = present.file.storage
    original_exists = storage.exists
    checked = []

    def exists(name):
        checked.append(name)
        if denied and name == uncertain.file.name:
            raise PermissionError("access denied")
        return original_exists(name)

    monkeypatch.setattr(storage, "exists", exists)
    monkeypatch.setattr(storage, "delete", forbid_write)
    monkeypatch.setattr(storage, "save", forbid_write)
    monkeypatch.setattr(type(present), "purge_from_cache", forbid_write)
    stdout, stderr = io.StringIO(), io.StringIO()

    def invoke():
        call_command(
            "regenerate_broken_renditions",
            first.slug,
            second.slug,
            "--limit",
            "1",
            "--check-only",
            stdout=stdout,
            stderr=stderr,
        )

    if denied:
        with pytest.raises(CommandError, match="1 renditions could not be checked"):
            invoke()
        assert "access denied" in stderr.getvalue()
    else:
        invoke()
        assert not stderr.getvalue()
    counts = "present 1, missing 1, unknown 1" if denied else "present 2, missing 1, unknown 0"
    for blog in (first, second):
        assert f"Blog {blog.slug}: checked 1 posts, {counts}" in stdout.getvalue()
    assert f"checked images: 1, {counts}" in stdout.getvalue()
    assert Counter(checked) == Counter(r.file.name for r in (present, missing, uncertain))
