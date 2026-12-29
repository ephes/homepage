"""
Micropub handler for django-cast integration.

This module provides a Micropub handler that creates django-cast Post objects
from micropub requests, enabling IndieWeb publishing to your blog.
"""

import json
import logging
from collections import Counter
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4, uuid5

from cast.models import Blog, Post
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.html import format_html
from django.utils.text import slugify
from indieweb.handlers import MicropubContentHandler, MicropubEntry
from wagtail.blocks import StreamValue
from wagtail.images import get_image_model
from wagtail.log_actions import log as wagtail_log

from homepage.core.page_lookup import find_page_for_url

from .converters import ContentConverter
from .photos import create_image, delete_files_on_error, embed_uploaded_photos
from .validation import MAX_CATEGORY_COUNT, MAX_CATEGORY_TEXT_LENGTH, validate_category, validate_title

logger = logging.getLogger(__name__)
if TYPE_CHECKING:
    from homepage.users.models import User
else:
    User = get_user_model()

# Micropub property a client uses to choose the target blog (Micropub channels
# extension). Its value is a blog slug as advertised by ``q=channel``.
TARGET_BLOG_PROPERTY = "mp-channel"
DEFAULT_MICROPUB_BLOG_SLUG = "ephes_blog"
MAX_SLUG_ATTEMPTS = 100

# Property names that may be named in logs. Property *values* are never logged.
LOGGABLE_PROPERTY_NAMES = frozenset(
    {
        "name",
        "content",
        "summary",
        "published",
        "category",
        "photo",
        "location",
        "in-reply-to",
        "like-of",
        "repost-of",
        "bookmark-of",
        "syndication",
        "mp-slug",
        "mp-photo-alt",
        "mp-syndicate-to",
        "post-status",
        "visibility",
        TARGET_BLOG_PROPERTY,
    }
)

# What a post answers, likes, shares or bookmarks. A django-cast post has no place for it.
UNSUPPORTED_PROPERTIES = ("in-reply-to", "like-of", "repost-of", "bookmark-of")


class MicropubTargetError(ValueError):
    """The requested target blog does not exist or cannot be determined.

    Subclasses ``ValueError`` so django-indieweb answers with ``invalid_request``.
    """


class MicropubContentError(ValueError):
    """A submitted property value cannot be turned into a post.

    Subclasses ``ValueError`` so django-indieweb answers with ``invalid_request``.
    Messages never quote the submitted value: django-indieweb logs them.
    """


class MicropubPermissionError(ValueError):
    """The user lacks the Wagtail page permissions needed to publish into the target blog.

    Subclasses ``ValueError`` so django-indieweb rejects the request instead of
    treating it as a server error.
    """


class MicropubInternalError(RuntimeError):
    """An unexpected failure while creating a post, with the details removed.

    Stands in for the original exception, whose message or traceback could quote
    the submission; it names the original exception class only.
    """


# Errors whose messages are fixed text written in this module.
SAFE_ERRORS = (MicropubTargetError, MicropubContentError, MicropubPermissionError)


def get_default_blog_slug() -> str:
    """Return the slug of the blog used when a request does not select one."""
    return getattr(settings, "MICROPUB_DEFAULT_BLOG_SLUG", DEFAULT_MICROPUB_BLOG_SLUG)


def user_can_publish_into(blog: Blog, user) -> bool:
    """Return whether ``user`` may create and immediately publish a Post below ``blog``."""
    if not Post.can_create_at(blog):
        return False
    permissions = blog.permissions_for_user(user)
    return permissions.can_add_subpage() and permissions.can_publish_subpage()


def publishable_blogs_for_user(user) -> list[Blog]:
    """Return the live blogs ``user`` may publish Micropub posts into.

    Blogs whose slug is shared by another live blog are left out: a slug is the
    channel identifier, and ``_get_target_blog`` rejects ambiguous slugs.
    """
    blogs = list(Blog.objects.live().order_by("path"))
    slug_counts = Counter(blog.slug for blog in blogs)
    return [blog for blog in blogs if slug_counts[blog.slug] == 1 and user_can_publish_into(blog, user)]


class CastPostMicropubHandler(MicropubContentHandler):
    """
    Micropub handler for creating django-cast Post objects.

    This handler integrates micropub requests with django-cast's Wagtail-based
    blogging system, converting h-entry properties to Post model fields and
    StreamField content.
    """

    # The endpoint refuses every other value before it stores a photo or calls the handler.
    supported_post_statuses = ("published", "draft")
    supported_visibilities = ("public",)

    def __init__(self):
        super().__init__()
        self.converter = ContentConverter()

    def create_entry(
        self, properties: dict[str, list[Any]], user: User, *, submission: UUID | None = None
    ) -> MicropubEntry:
        """
        Create a new blog post from micropub properties.

        Args:
            properties: Normalized micropub properties (values are always lists)
            user: The authenticated user making the request
            submission: The ID of a filled-in form. The same user sending the same
                properties with it again gets the first post instead of a second one.

        Returns:
            MicropubEntry with the created post's URL
        """
        # Operational facts only. Property values (content, categories, photo URLs,
        # titles and slugs derived from them) never go to the logs.
        logger.info(
            "Micropub create: properties=%s categories=%d photos=%d",
            self._loggable_property_names(properties),
            len(properties.get("category", [])),
            len(properties.get("photo", [])),
        )

        # django-indieweb logs the message of a ``ValueError`` and the traceback of
        # anything else. Exceptions raised below (by Wagtail, the database, the
        # converter, ...) can quote the submission, so only this module's own
        # errors, whose messages are fixed text, leave unchanged. Everything else
        # is replaced, outside the ``except`` block, by an error without message
        # details, cause or context.
        failure: Exception
        try:
            if any(value for name in UNSUPPORTED_PROPERTIES for value in properties.get(name, [])):
                raise MicropubContentError("Replies, likes, reposts and bookmarks are not supported")
            categories = self._get_categories(properties)
            # Extract basic properties
            title = self._get_title(properties)
            try:
                validate_title(title)
            except ValidationError:
                raise MicropubContentError("Title is not valid") from None
            content = self._get_content(properties)
            published = self._get_published_date(properties)

            with transaction.atomic(), delete_files_on_error() as images:
                key = self._submission_key(submission, properties, user)
                return self._create_post(properties, user, title, content, published, categories, images, key)
        except SAFE_ERRORS as error:
            logger.warning("Micropub create failed: %s", type(error).__name__)
            raise
        except ValueError as error:
            logger.warning("Micropub create failed: %s", type(error).__name__)
            failure = MicropubContentError("The request could not be processed")
        except Exception as error:
            logger.warning("Micropub create failed: %s", type(error).__name__)
            failure = MicropubInternalError(f"Micropub create failed ({type(error).__name__})")
        raise failure

    @staticmethod
    def _submission_key(submission: UUID | None, properties: dict[str, list[Any]], user: User) -> UUID:
        """The ``translation_key`` of the post, which Wagtail keeps unique per language.

        Derived from the input too: changed text is a post of its own, and no
        client can name the key of an existing page.
        """
        if submission is None:
            return uuid4()
        return uuid5(submission, json.dumps([user.pk, properties], sort_keys=True))

    @staticmethod
    def _loggable_property_names(properties: dict[str, list[Any]]) -> str:
        """Return the known property names of a request plus a count of the others.

        Unknown names are client-chosen text, so only their number is reported.
        """
        known = sorted(name for name in properties if name in LOGGABLE_PROPERTY_NAMES)
        unknown = len(properties) - len(known)
        return ",".join(known) + (f" (+{unknown} other)" if unknown else "")

    def _get_categories(self, properties: dict[str, list[Any]]) -> list[str]:
        """Return the category names, rejecting values that cannot become tags."""
        values = properties.get("category", [])
        if len(values) > MAX_CATEGORY_COUNT:
            raise MicropubContentError(f"Categories must contain at most {MAX_CATEGORY_COUNT} entries")
        text_length = 0
        for category in values:
            if not isinstance(category, str):
                raise MicropubContentError("Categories must be given as text")
            text_length += len(category)
            if text_length > MAX_CATEGORY_TEXT_LENGTH:
                raise MicropubContentError(f"Categories must fit in {MAX_CATEGORY_TEXT_LENGTH} characters")

        categories = []
        for category in values:
            if not category.strip():
                continue
            try:
                validate_category(category)
            except ValidationError:
                raise MicropubContentError("Category is not valid") from None
            categories.append(category)
        return categories

    def _create_post(
        self,
        properties: dict[str, list[Any]],
        user: User,
        title: str,
        content: str,
        published: datetime,
        categories: list[str],
        images: list[Any],
        key: UUID,
    ) -> MicropubEntry:
        """Create the post and publish it unless it is a draft.

        Runs inside a transaction, so failures leave no partial post. Every
        Wagtail image created for it is added to ``images``.
        """
        # Resolve the explicitly selected (or configured default) blog and make sure
        # the user may add and publish posts there before writing anything.
        blog = self._get_target_blog(properties, user)
        selected_slug = blog.slug
        # Serialize sibling allocation and treebeard's child path update for
        # concurrent Micropub creates under the same parent.
        blog = Blog.objects.select_for_update().filter(pk=blog.pk).first()
        # The preliminary decision may predate a lock wait. Keep the selected
        # identity and re-evaluate liveness/ambiguity on the locked row.
        if (
            blog is None
            or not blog.live
            or blog.slug != selected_slug
            or Blog.objects.live().filter(slug=selected_slug).exclude(pk=blog.pk).exists()
        ):
            raise MicropubTargetError("No unique live blog matches the selected target")
        # Wagtail caches group/page permissions on the user instance. A fresh
        # instance also sees deactivation and group changes committed while we
        # waited, without relying on private permission-cache attributes.
        current_user = User.objects.filter(pk=user.pk).first()
        if current_user is None or not user_can_publish_into(blog, current_user):
            raise MicropubPermissionError("The user may not publish posts in the selected blog")
        if (existing := Post.objects.filter(translation_key=key).first()) is not None:
            logger.info("Micropub create: post id=%s exists from the same submission", existing.pk)
            return MicropubEntry(url=existing.get_url(), properties=properties)
        base_slug = slugify(title) or "post"
        max_length = Post._meta.get_field("slug").max_length
        for attempt in range(1, MAX_SLUG_ATTEMPTS + 1):
            suffix = "" if attempt == 1 else f"-{attempt}"
            slug = base_slug[: max_length - len(suffix)] + suffix
            if not blog.get_children().filter(slug=slug).exists():
                break
        else:
            raise MicropubContentError("No available post slug")

        # Create the post as a draft first
        post = Post(
            title=title,
            slug=slug,
            translation_key=key,
            visible_date=published,
            owner=user,
            live=False,  # Start as draft
            has_unpublished_changes=True,
        )

        # Uploaded photos become Wagtail images with the title of the post.
        def store_photo(name: str, alt: str) -> Any:
            images.append(create_image(name, alt, title=title, user=current_user))
            return images[-1]

        # Set the body content using StreamField
        blocks = embed_uploaded_photos(self.converter.convert_content(content, properties), store_photo)
        # Using 'overview' as the main content area
        post.body = StreamValue(stream_block=Post.body.field.stream_block, stream_data=[("overview", blocks)])

        # Add the post as a child of the blog
        blog.add_child(instance=post)

        # Body and categories are complete before the one and only revision is
        # saved, so the revision that goes live is the whole post. A failure here
        # (or anywhere below) rolls the transaction back: nothing is published.
        if categories:
            post.tags.add(*categories)
        revision = post.save_revision(user=user)

        # The "edited" entry makes the post show up in the Wagtail admin's "Your
        # most recent edits". Wagtail itself logs the creation (add_child above)
        # and the publication (publish() below).
        wagtail_log(instance=post, action="wagtail.edit", user=user, data={})

        # A draft ends here, like "Save draft" in the CMS.
        publish = properties.get("post-status") in (None, [], ["published"])
        if publish:
            # Publish through Wagtail's revision API, exactly like the CMS does: it
            # sets the live/first-published fields and the live revision, writes the
            # publish log entry and sends ``page_published`` once.
            try:
                revision.publish(user=user)
            except ValidationError:
                # Publication policy said no; answer as an invalid request, not a 500.
                raise MicropubContentError("The post cannot be published") from None

        # Get the URL - need to refresh from DB to get the correct URL
        post.refresh_from_db()

        # For local development, just return the path instead of full URL
        # The view will handle making it absolute with the correct domain
        post_path = post.get_url()

        outcome = "published post" if publish else "saved draft"
        logger.info("Micropub create: %s id=%s in blog id=%s", outcome, post.pk, blog.pk)

        return MicropubEntry(url=post_path, properties=properties)  # Return path, not full URL

    def _get_title(self, properties: dict[str, list[Any]]) -> str:
        """Extract title from properties or generate from content."""
        name = properties.get("name", [""])
        if name and name[0]:
            return str(name[0])

        # If no name, generate from content
        content = self.converter.plain_text(self._get_content(properties), properties)
        if content:
            # Take first 50 characters of the text as title
            title = content[:50]
            if len(content) > 50:
                title += "..."
            return title

        return "Untitled Post"

    def _get_content(self, properties: dict[str, list[Any]]) -> str:
        """Extract content from properties."""
        content = properties.get("content", [""])
        if content and content[0]:
            # Handle both plain text and HTML content
            content_value = content[0]
            if isinstance(content_value, dict):
                # Micropub JSON format with html/text keys
                return content_value.get("html", content_value.get("text", ""))
            return str(content_value)
        return ""

    def _get_published_date(self, properties: dict[str, list[Any]]) -> datetime:
        """Extract published date or use current time."""
        published = properties.get("published", [""])
        if published and published[0]:
            try:
                # Parse ISO format date
                value = datetime.fromisoformat(str(published[0]).replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                logger.warning("Micropub create: unparseable published date, using the current time")
            else:
                try:
                    if timezone.is_naive(value):
                        value = timezone.make_aware(value, timezone.get_default_timezone())
                    value.astimezone(UTC)
                except (OverflowError, ValueError):
                    raise MicropubContentError("Published date is outside the supported UTC range") from None
                return value

        return timezone.now()

    def _get_target_blog(self, properties: dict[str, list[Any]], user: User) -> Blog:
        """Return the blog the post should be created in, enforcing page permissions.

        The blog is chosen explicitly via the ``mp-channel`` property (a blog slug) or,
        when absent, the configured ``MICROPUB_DEFAULT_BLOG_SLUG``. There is no fallback
        to an arbitrary blog.

        Raises:
            MicropubTargetError: no unique live blog matches the selection
            MicropubPermissionError: the user may not add and publish posts there
        """
        requested = [value for value in properties.get(TARGET_BLOG_PROPERTY, []) if value]
        if len(requested) > 1:
            raise MicropubTargetError("Only one target blog may be selected")
        if requested:
            if not isinstance(requested[0], str):
                raise MicropubTargetError("Target blog must be given as a blog slug")
            slug = requested[0].strip()
        else:
            slug = get_default_blog_slug()
        if not slug:
            raise MicropubTargetError("No target blog selected")

        blogs = list(Blog.objects.live().filter(slug=slug)[:2])
        if len(blogs) != 1:
            # The slug is request data and this message is logged: keep it out.
            raise MicropubTargetError("No unique live blog matches the selected target")
        blog = blogs[0]

        if not user_can_publish_into(blog, user):
            raise MicropubPermissionError(f"User {user.pk} may not publish posts in blog {blog.pk}")

        return blog

    def get_entry(self, url: str, user: User) -> MicropubEntry | None:
        """
        Retrieve an existing post by URL.

        Args:
            url: The URL of the post
            user: The authenticated user

        Returns:
            MicropubEntry if found and user has access, None otherwise
        """
        page = find_page_for_url(url)
        if not isinstance(page, Post):
            return None
        # Source queries hand out page content for editing, so require Wagtail edit
        # permission on the page itself rather than ownership or superuser status.
        if not page.permissions_for_user(user).can_edit():
            return None
        return MicropubEntry(
            url=page.get_full_url(),
            properties=self._post_to_properties(page.get_latest_revision_as_object(), using=page._state.db),
        )

    def _post_to_properties(self, post: Post, *, using: str | None) -> dict[str, list[Any]]:
        """Convert a Post object back to micropub properties."""
        properties = {
            "name": [post.title],
            "published": [post.visible_date.isoformat()],
            "category": list(post.tags.values_list("name", flat=True)),
        }

        # Check raw names before StreamValue can omit unknown block types.
        supported = {"paragraph", "code", "image"}
        for section in post.body.raw_data:
            if section.get("type") not in {"overview", "detail"} or any(
                block.get("type") not in supported for block in section.get("value", [])
            ):
                raise MicropubContentError("Source contains unsupported content blocks")

        blocks = [block for section in post.body for block in section.value]
        image_model = get_image_model()
        # Cast's pinned chooser leaves IDs unresolved; ordinary Wagtail choosers
        # may already supply instances. Fetch only the former, once per source.
        unresolved_images = image_model.objects.using(using).in_bulk(
            {block.value for block in blocks if block.block_type == "image" and isinstance(block.value, int)}
        )
        content_parts = []
        for block in blocks:
            if block.block_type == "paragraph":
                content_parts.append(block.render())
            elif block.block_type == "code":
                data = block.block.get_prep_value(block.value)
                if not isinstance(data.get("source"), str) or not isinstance(data.get("language"), str):
                    raise MicropubContentError("Source code cannot be represented")
                content_parts.append(
                    format_html('<pre><code class="language-{}">{}</code></pre>', data["language"], data["source"])
                )
            elif block.block_type == "image":
                image = unresolved_images.get(block.value) if isinstance(block.value, int) else block.value
                if not isinstance(image, image_model):
                    raise MicropubContentError("Source image cannot be represented")
                content_parts.append(format_html('<img src="{}" alt="{}">', image.file.url, image.default_alt_text))

        properties["content"] = [{"html": "".join(content_parts)}]

        return properties

    # Update, delete and undelete are not supported. django-indieweb treats a handler that returns
    # normally as success (``delete`` answers 204, ``update``/``undelete`` read ``entry.url``), so these
    # must raise ``ValueError``; the endpoint then answers ``400 invalid_request`` and leaves the post as is.

    def update_entry(self, url: str, updates: dict[str, Any], user: User) -> MicropubEntry | None:
        """Reject post updates: they are not supported."""
        raise ValueError("Micropub update is not supported")

    def delete_entry(self, url: str, user: User) -> bool:
        """Reject post deletion: it is not supported."""
        raise ValueError("Micropub delete is not supported")

    def undelete_entry(self, url: str, user: User) -> MicropubEntry | None:
        """Reject post undeletion: it is not supported."""
        raise ValueError("Micropub undelete is not supported")

    def get_config(self, user: User) -> dict[str, Any]:
        """
        Return micropub configuration.

        This tells micropub clients what features are supported. There is no
        ``media-endpoint`` key: django-indieweb fills an empty one with its own
        media endpoint (``indieweb:media``), which stores uploads in the default
        storage, so ``q=config`` and ``q=media-endpoint`` name that endpoint.
        Posts are not syndicated anywhere, so ``syndicate-to`` stays empty.
        """
        return {
            "channels": [{"uid": blog.slug, "name": blog.title} for blog in publishable_blogs_for_user(user)],
            "syndicate-to": [],
            "post-types": [
                {
                    "type": "note",
                    "name": "Note",
                },
                {
                    "type": "article",
                    "name": "Article",
                },
                {
                    "type": "photo",
                    "name": "Photo",
                },
            ],
        }
