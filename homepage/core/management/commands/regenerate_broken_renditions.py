from collections import Counter
from contextlib import suppress
from dataclasses import dataclass, field
from functools import partial
from hashlib import sha256
from itertools import batched, chain
from pathlib import Path
from shlex import quote
from uuid import uuid4

from cast.models import Blog, Gallery, Post
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connections, router, transaction
from django.db.models import Prefetch
from wagtail.images import get_image_model

CACHE_PURGE_BATCH_SIZE = 100


@dataclass
class RepairResult:
    """What happened to the renditions that were looked at."""

    regenerated: list = field(default_factory=list)
    # (rendition pk, stored file name, reason) for renditions whose database row was left as it was
    unknown: list = field(default_factory=list)
    failed: list = field(default_factory=list)
    # (database alias, rendition pk, replacement file name, reason)
    cache_pending: list = field(default_factory=list)

    stale: list = field(default_factory=list)

    def extend(self, other: "RepairResult") -> None:
        self.regenerated.extend(other.regenerated)
        self.unknown.extend(other.unknown)
        self.failed.extend(other.failed)
        self.cache_pending.extend(other.cache_pending)
        self.stale.extend(other.stale)

    @property
    def incomplete(self) -> bool:
        return bool(self.unknown or self.failed or self.cache_pending)


@dataclass
class RepairCounts:
    regenerated: int = 0
    unknown: int = 0
    failed: int = 0
    cache_pending: int = 0

    def add(self, other: "RepairCounts") -> None:
        self.regenerated += other.regenerated
        self.unknown += other.unknown
        self.failed += other.failed
        self.cache_pending += other.cache_pending


def _record_committed_repair(rendition, alias, result: RepairResult) -> None:
    """Runs after the attachment commits, so an interrupted purge still leaves a receipt."""
    result.regenerated.append(rendition)
    try:
        rendition.purge_from_cache()
    except Exception as error:  # noqa: BLE001 - cache failure cannot undo a committed repair
        result.cache_pending.append((alias, rendition.pk, rendition.file.name, repr(error)[:300]))
    except KeyboardInterrupt:
        result.cache_pending.append((alias, rendition.pk, rendition.file.name, "cache purge interrupted"))
        raise


def _repair_alias(rendition_model, *, instance=None):
    alias = (
        router.db_for_write(rendition_model)
        if instance is None
        else router.db_for_write(rendition_model, instance=instance)
    )
    if alias not in connections:
        raise CommandError(f"Unknown rendition writer database alias: {alias!r}")
    if instance is not None and instance._state.db != alias:
        raise CommandError(f"Rendition repair requires the source to be loaded from writer database {alias!r}")
    if not transaction.get_autocommit(using=alias):
        raise CommandError(f"Rendition repair requires autocommit on database {alias!r}; run it outside a transaction")
    return alias


def _rendition_digest(file, size: int) -> bytes:
    digest = sha256()
    remaining = size
    while remaining > 0 and (chunk := file.read(min(remaining, 64 * 1024))):
        digest.update(chunk)
        remaining -= len(chunk)
    if remaining != 0 or file.read(1):
        raise OSError(f"Rendition stream size does not match the expected {size} bytes")
    return digest.digest()


def regenerate_renditions_for_image(image) -> RepairResult:
    """
    Regenerate the renditions of an image whose file is definitely missing from storage.

    Only a clear "does not exist" answer from the storage backend counts as missing.
    If the storage cannot say (throttling, an outage, denied access, ...) the rendition
    is reported as unknown and left alone. A missing rendition keeps its database row:
    the new file is generated and verified in storage before attachment in a transaction.
    Failed or interrupted attempts compensate only owned, unreferenced output.
    Repair requires autocommit on the rendition database so attachment commits
    independently. Cache invalidation follows that commit.
    """
    alias = _repair_alias(image.renditions.model, instance=image)
    result = RepairResult()
    try:
        _regenerate_missing_renditions(image, alias, result)
    except KeyboardInterrupt as interrupt:
        # Renditions committed before the interruption still need their receipt.
        interrupt.partial_repair_result = result
        raise
    return result


def _stored_file_exists(rendition):
    name = rendition.file.name
    try:
        return bool(name) and rendition.file.storage.exists(name), None
    except Exception as error:  # noqa: BLE001 - any storage error leaves existence unknown
        return None, f"storage check failed: {error!r}"


def _source_identity(image, rendition_filter):
    # Compare the filter inputs themselves: Wagtail's stored key is a shortened hash.
    vary_values = tuple(
        getattr(image, field, "")
        for operation in rendition_filter.operations
        for field in getattr(operation, "vary_fields", ())
    )
    return image.file.name, image.file_hash, image.width, image.height, vary_values


def _regenerate_missing_renditions(image, alias, result: RepairResult) -> None:
    for rendition in image.renditions.using(alias):
        stored_name = rendition.file.name
        observed = (
            stored_name,
            rendition.image_id,
            rendition.filter_spec,
            rendition.focal_point_key,
            rendition.width,
            rendition.height,
        )
        exists, error_message = _stored_file_exists(rendition)
        if error_message:
            result.unknown.append((rendition.pk, stored_name, error_message))
            continue
        if exists:
            continue
        allocated_name = None
        owned_output = False
        storage = rendition.file.storage
        failures = result.failed
        failure_context = "regeneration failed"
        try:
            rendition_filter = rendition.filter
            # Judge the row against the stored source: the loaded image may already be outdated.
            current_image = type(image).objects.using(alias).get(pk=image.pk)
            if rendition_filter.get_cache_key(current_image) != rendition.focal_point_key:
                result.stale.append((rendition.pk, stored_name))
                continue
            if rendition_filter.get_cache_key(image) != rendition.focal_point_key:
                raise RuntimeError("Source image changed before regeneration; retry with the current source")
            source_identity = _source_identity(image, rendition_filter)
            # A distinct name keeps the missing row's old path and existing objects intact.
            with image.generate_rendition_file(rendition_filter) as new_file:
                rendition.file = new_file
                filename = f"repair-{uuid4().hex}{Path(new_file.name).suffix}"
                expected_name = rendition.file.field.generate_filename(rendition, filename)
                if storage.exists(expected_name):
                    raise FileExistsError(f"Repair destination already exists: {expected_name}")
                expected_size = new_file.size
                new_file.seek(0)
                expected_digest = _rendition_digest(new_file, expected_size)
                new_file.seek(0)
                rendition.file.save(filename, new_file, save=False)
                allocated_name = rendition.file.name
                owned_output = allocated_name == expected_name and allocated_name != stored_name
            if not storage.exists(allocated_name):
                raise FileNotFoundError(f"Published repair is missing: {allocated_name}")
            try:
                published_size = storage.size(allocated_name)
            except NotImplementedError:
                pass  # The readback still verifies content for backends without size support.
            else:
                if published_size != expected_size:
                    raise OSError(f"Published repair size is {published_size} bytes, expected {expected_size}")
            with storage.open(allocated_name, "rb") as published_file:
                if _rendition_digest(published_file, expected_size) != expected_digest:
                    raise OSError("Published repair content does not match the generated rendition")
            # Roll back even a save hook that writes the row and then raises. Cleanup queries
            # run after the transaction exits, so a database failure cannot poison them.
            with transaction.atomic(using=alias, durable=True):
                # Lock the image before the rendition, the order in which Wagtail's image
                # replacement updates the image and then deletes its renditions. Image deletion
                # removes renditions first, so the rendition lock must not wait.
                features = connections[alias].features
                locked_image = (
                    type(image)
                    .objects.using(alias)
                    .select_for_update(no_key=features.has_select_for_no_key_update)
                    .get(pk=image.pk)
                )
                try:
                    current = (
                        type(rendition)
                        .objects.using(alias)
                        .select_related("image")  # later steps must not read the image through the router
                        .select_for_update(of=("self",), nowait=features.has_select_for_update_nowait)
                        .get(pk=rendition.pk)
                    )
                except DatabaseError as error:
                    if getattr(error.__cause__, "sqlstate", None) != "55P03":  # lock_not_available
                        raise
                    raise RuntimeError("Rendition is locked by another change; retry later") from error
                identity = (
                    current.file.name,
                    current.image_id,
                    current.filter_spec,
                    current.focal_point_key,
                    current.width,
                    current.height,
                )
                if identity != observed:
                    raise RuntimeError("Rendition changed during regeneration; current row was left unchanged")
                if _source_identity(locked_image, rendition_filter) != source_identity:
                    raise RuntimeError("Source image changed during regeneration; current row was left unchanged")
                try:
                    original_exists = bool(stored_name) and storage.exists(stored_name)
                except Exception:  # noqa: BLE001 - an inconclusive check must refuse attachment
                    failures = result.unknown
                    failure_context = "storage recheck failed"
                    raise
                if original_exists:
                    raise RuntimeError("Original rendition file reappeared during regeneration")
                current.file.name = rendition.file.name
                current.width, current.height = rendition.width, rendition.height
                current.save(using=alias, update_fields=["file", "width", "height"])
                transaction.on_commit(partial(_record_committed_repair, current, alias, result), using=alias)
                rendition = current
        except (Exception, KeyboardInterrupt) as error:  # noqa: BLE001 - compensate before reporting or interrupting
            if allocated_name and any(committed.file.name == allocated_name for committed in result.regenerated):
                raise  # The attachment committed (e.g. Ctrl-C in the cache purge); nothing to compensate.
            cleanup_problem = ""
            if allocated_name:
                if not owned_output:
                    cleanup_problem = (
                        f"; retained {allocated_name!r}: storage changed the name; ownership is uncertain"
                    )
                else:
                    try:
                        referenced = type(rendition).objects.using(alias).filter(file=allocated_name).exists()
                        if not referenced:
                            storage.delete(allocated_name)
                    except Exception as cleanup_error:  # noqa: BLE001 - preserve the primary failure
                        cleanup_problem = f"; cleanup failed for {allocated_name!r}: {cleanup_error!r}"
            if isinstance(error, KeyboardInterrupt):
                if cleanup_problem:
                    failures.append((rendition.pk, stored_name, f"regeneration interrupted{cleanup_problem}"))
                raise
            failures.append((rendition.pk, stored_name, f"{failure_context}: {error!r}{cleanup_problem}"))


def _post_images(post, alias):
    yield from post.images.db_manager(alias).all()
    for gallery in post.galleries.db_manager(alias).all():
        yield from gallery.images.db_manager(alias).all()


def _iter_post_repairs(post, seen_images):
    alias = _repair_alias(get_image_model().get_rendition_model(), instance=post)
    for image in _post_images(post, alias):
        identity = (image._state.db, image.pk)
        if identity not in seen_images:
            result = regenerate_renditions_for_image(image)
            seen_images.add(identity)
            yield result


def regenerate_renditions_for_post(post, *, seen_images: set | None = None) -> RepairResult:
    """Repair each image once, optionally sharing invocation-wide identities."""
    if seen_images is None:
        seen_images = set()
    result = RepairResult()
    for image_result in _iter_post_repairs(post, seen_images):
        result.extend(image_result)
    return result


def _blog_posts(blog, alias, image_model, limit):
    post_queryset = (
        Post.objects.using(alias)
        .descendant_of(blog)
        .order_by("-visible_date", "-pk")
        .prefetch_related(
            Prefetch("images", queryset=image_model.objects.using(alias)),
            Prefetch("galleries", queryset=Gallery.objects.using(alias)),
            Prefetch("galleries__images", queryset=image_model.objects.using(alias)),
        )
    )
    if limit is not None:
        post_queryset = post_queryset[:limit]
    return post_queryset.iterator(chunk_size=100)


class Command(BaseCommand):
    help = (
        "When the renditions were deleted from s3 - regenerate the ones that are missing. "
        "Provide slugs for blogs where renditions should be regenerated. All posts of each "
        "blog are checked unless --limit is given. Renditions whose state cannot be "
        "determined are never deleted or replaced. Shared images are checked once per invocation."
    )

    def add_arguments(self, parser):
        parser.add_argument("--check-only", action="store_true", help="Count rendition states without repairing.")
        parser.add_argument("blog_slugs", nargs="*", type=str)
        parser.add_argument(
            "--retry-cache-purge",
            nargs="+",
            type=int,
            metavar="RENDITION_ID",
            help="Retry cache invalidation of current rows on --database; never generate files.",
        )
        parser.add_argument(
            "--database",
            metavar="ALIAS",
            help="Database alias reported by repair (required for --retry-cache-purge).",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Only check the newest LIMIT posts of each blog (default: all posts).",
        )

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit is not None and limit < 1:
            raise CommandError("--limit must be a positive number")
        alias = options["database"]
        if options["retry_cache_purge"]:
            if options["check_only"]:
                raise CommandError("--check-only cannot be combined with --retry-cache-purge")
            if options["blog_slugs"] or limit is not None:
                raise CommandError("--retry-cache-purge is used without blog slugs or --limit")
            if alias is None:
                raise CommandError("--retry-cache-purge requires the reported --database alias")
            if alias not in connections:
                raise CommandError(f"Unknown database alias: {alias!r}")
            Rendition = get_image_model().get_rendition_model()
            renditions = Rendition.objects.using(alias).select_related("image")
            pending = []
            min_pk, max_pk = connections[alias].ops.integer_field_range(Rendition._meta.pk.get_internal_type())
            for batch in batched(dict.fromkeys(options["retry_cache_purge"]), CACHE_PURGE_BATCH_SIZE):
                # Match exact lookup behavior for IDs outside the database column's integer range.
                current = renditions.in_bulk([pk for pk in batch if min_pk <= pk <= max_pk])
                for pk in batch:
                    rendition = current.get(pk)
                    if rendition is None:
                        self.stderr.write(f"rendition {pk} on database {alias!r}: row no longer exists; skipped")
                        continue
                    try:
                        rendition.purge_from_cache()
                    except Exception as error:
                        pending.append(pk)
                        self.stderr.write(
                            f"rendition {pk} on database {alias!r}: cache purge failed: {repr(error)[:300]}"
                        )
            if pending:
                ids = " ".join(map(str, pending))
                raise CommandError(f"Retry with --retry-cache-purge {ids} --database={quote(alias)}")
            self.stdout.write("Cache purge completed; no rendition files were generated.")
            return
        if alias is not None:
            raise CommandError("--database requires --retry-cache-purge")
        if not options["blog_slugs"]:
            raise CommandError("Provide blog slugs or --retry-cache-purge")
        image_model = get_image_model()
        rendition_model = image_model.get_rendition_model()
        alias = router.db_for_write(rendition_model) if options["check_only"] else _repair_alias(rendition_model)
        blog_queryset = Blog.objects.using(alias)
        blogs = {}
        for slug in options["blog_slugs"]:
            try:
                blog = blog_queryset.get(slug=slug)
            except Blog.DoesNotExist as error:
                raise CommandError(f"Blog with slug {slug!r} does not exist; nothing was changed") from error

            except Blog.MultipleObjectsReturned as error:
                matches = blog_queryset.filter(slug=slug).values_list("pk", "url_path")
                candidates = ", ".join(f"page {pk} ({path})" for pk, path in matches)
                raise CommandError(
                    f"Blog slug {slug!r} is ambiguous: {candidates}. "
                    "Identify the intended blog in the Wagtail page tree and use a unique slug; nothing was changed."
                ) from error

            blogs.setdefault(blog.pk, blog)

        if options["check_only"]:
            self._check_blogs(blogs.values(), alias, image_model, limit)
            return

        total = RepairCounts()
        seen_images = set()
        try:
            for blog in blogs.values():
                self.stdout.write(f"Blog: {blog.slug} {blog.title}")
                blog_counts = RepairCounts()
                post_count = 0
                for post in _blog_posts(blog, alias, image_model, limit):
                    post_count += 1
                    blog_counts.add(self._repair_and_report_post(post, seen_images, total))
                self.stdout.write(
                    f"Blog {blog.slug}: checked {post_count} posts, regenerated {blog_counts.regenerated}, "
                    f"unknown {blog_counts.unknown}, failed {blog_counts.failed}"
                )
        except KeyboardInterrupt:
            # A failed diagnostic must not mask the interruption.
            with suppress(Exception, KeyboardInterrupt):
                self.stderr.write(
                    f"Repair interrupted after checking {len(seen_images)} images: regenerated {total.regenerated}, "
                    f"unknown {total.unknown}, failed {total.failed}, cache purge pending {total.cache_pending}"
                )
            raise
        self.stdout.write(f"checked images: {len(seen_images)}")
        self.stdout.write(f"generated renditions: {total.regenerated}")
        if total.unknown or total.failed or total.cache_pending:
            raise CommandError(
                f"{total.unknown} renditions could not be checked and {total.failed} could not be "
                f"regenerated. They were left unchanged; rerun the command to retry. "
                f"{total.cache_pending} committed repairs have cache purge pending; "
                "use --retry-cache-purge with the reported IDs and --database alias."
            )

    def _check_image(self, image, alias):
        states = Counter()
        for rendition in image.renditions.using(alias):
            exists, error = _stored_file_exists(rendition)
            if error:
                states["unknown"] += 1
                self.stderr.write(f"rendition {rendition.pk} ({rendition.file.name}): {error}")
            else:
                states["present" if exists else "missing"] += 1
        return states

    def _check_blogs(self, blogs, alias, image_model, limit):
        by_image = {}
        total = Counter()
        for blog in blogs:
            seen = set()
            counts = Counter()
            post_count = 0
            for post in _blog_posts(blog, alias, image_model, limit):
                post_count += 1
                for image in _post_images(post, alias):
                    if image.pk in seen:
                        continue
                    seen.add(image.pk)
                    if image.pk not in by_image:
                        states = self._check_image(image, alias)
                        by_image[image.pk] = states
                        total.update(states)
                    counts.update(by_image[image.pk])
            self.stdout.write(
                f"Blog {blog.slug}: checked {post_count} posts, present {counts['present']}, "
                f"missing {counts['missing']}, unknown {counts['unknown']}"
            )
        self.stdout.write(
            f"checked images: {len(by_image)}, present {total['present']}, "
            f"missing {total['missing']}, unknown {total['unknown']}"
        )
        if total["unknown"]:
            raise CommandError(f"{total['unknown']} renditions could not be checked")

    def _repair_and_report_post(self, post, seen_images, total: RepairCounts) -> RepairCounts:
        counts = RepairCounts()
        try:
            for result in _iter_post_repairs(post, seen_images):
                self._record_image_result(result, counts, total)
        except KeyboardInterrupt as interrupt:
            partial = getattr(interrupt, "partial_repair_result", None)
            if partial is not None:
                del interrupt.partial_repair_result
                # A failed diagnostic must not mask the interruption.
                with suppress(Exception):
                    self._record_image_result(partial, counts, total)
            raise
        self.stdout.write(
            f"  post {post.pk} {post}: regenerated {counts.regenerated}, "
            f"unknown {counts.unknown}, failed {counts.failed}"
        )
        return counts

    def _record_image_result(self, result: RepairResult, counts: RepairCounts, total: RepairCounts) -> None:
        image_counts = RepairCounts(
            len(result.regenerated), len(result.unknown), len(result.failed), len(result.cache_pending)
        )
        counts.add(image_counts)
        total.add(image_counts)
        self._report_repair_problems(result)

    def _report_repair_problems(self, result: RepairResult) -> None:
        for pk, stored_name in result.stale:
            self.stdout.write(f"    rendition {pk} ({stored_name}) skipped: stale focal point key")
        for pk, stored_name, reason in chain(result.unknown, result.failed):
            self.stderr.write(f"    rendition {pk} ({stored_name}) left unchanged: {reason}")
        for alias, pk, stored_name, reason in result.cache_pending:
            self.stderr.write(
                f"rendition {pk} ({stored_name}) repaired; cache purge pending: {reason}. "
                f"Retry with --retry-cache-purge {pk} --database={quote(alias)}"
            )
