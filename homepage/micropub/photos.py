"""Store the uploaded photos of a Micropub post as Wagtail images.

django-indieweb puts an upload into the storage and names it by its address. In a text block
the CMS would drop the photo when the post is saved, so each upload becomes an image block.
"""

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, PageElement, Tag
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from indieweb.micropub_media import MICROPUB_MEDIA_STORAGE_PREFIX
from PIL import Image
from wagtail.images import get_image_model
from wagtail.utils.file import hash_filelike

from .converters import ContentConverter
from .media import remove_gps

WagtailImage = get_image_model()
MAX_ALT_TEXT_LENGTH = WagtailImage._meta.get_field("description").max_length
# Audio and video uploads share the prefix but are no images. A GIF stays where it is, because
# django-cast's image block shows only a still picture of it.
UPLOADED_PHOTO = re.compile(rf"{MICROPUB_MEDIA_STORAGE_PREFIX}/[0-9a-f]{{32}}\.(?:heic|heif|jpg|png|webp)$")

Block = tuple[str, Any]


def uploaded_photo_name(url: str) -> str | None:
    """Return the storage name of a photo uploaded here, ``None`` for any other address."""
    match = UPLOADED_PHOTO.search(url)
    if match is None:
        return None
    stored_url = default_storage.url(match[0])
    # A storage without a host of its own (local development) gives only the path.
    return match[0] if stored_url in (url, urlsplit(url).path) else None


def create_image(name: str, alt: str, *, title: str, user) -> Any:
    """Create a Wagtail image with its own copy of the upload ``name``; ``ValueError`` if that fails."""
    if len(alt) > MAX_ALT_TEXT_LENGTH:
        raise ValueError("Photo alternative text is too long")
    try:
        with default_storage.open(name) as upload:
            data = upload.read()
        # Uploads from before 2026-12-22 were stored with their position.
        content = remove_gps(SimpleUploadedFile(PurePosixPath(name).name, data, content_type=None))
        # Decode it now: a damaged photo would only fail when its sizes are made for the published page.
        with Image.open(content) as image:
            image.load()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("The uploaded photo cannot be read") from exc
    return WagtailImage.objects.create(
        title=title,
        description=alt,
        file=content,
        file_size=content.size,
        file_hash=hash_filelike(content),
        uploaded_by_user=user,
    )


def embed_uploaded_photos(blocks: list[Block], create: Callable[[str, str], Any]) -> list[Block]:
    """Replace each uploaded photo in a paragraph by an image block, splitting the text around it.

    ``create`` gets the storage name and the alternative text and returns the Wagtail image.
    """
    result: list[Block] = []
    for block_type, value in blocks:
        paragraph = None
        if block_type == "paragraph" and MICROPUB_MEDIA_STORAGE_PREFIX in value:
            paragraph = BeautifulSoup(value, "html.parser").find("p", recursive=False)
        nodes = [(node, _uploaded_name(node)) for node in paragraph.contents] if paragraph else []
        if any(name for _, name in nodes):
            result.extend(_split_paragraph(nodes, create))
        else:
            result.append((block_type, value))
    return result


def _uploaded_name(node: PageElement) -> str | None:
    return uploaded_photo_name(node.get("src", "")) if isinstance(node, Tag) and node.name == "img" else None


def _split_paragraph(
    nodes: list[tuple[PageElement, str | None]], create: Callable[[str, str], Any]
) -> Iterator[Block]:
    text = BeautifulSoup("<p></p>", "html.parser")
    for node, name in nodes:
        if name is None:
            text.p.append(node)
            continue
        yield from _text_block(text)
        text.p.clear()
        yield "image", create(name, node.get("alt", ""))
    yield from _text_block(text)


def _text_block(text: BeautifulSoup) -> Iterator[Block]:
    if text.get_text(strip=True) or text.p.find(lambda tag: tag.name != "br"):
        # Sanitizing again also keeps a foreign ``<img>`` in the form that the editor refuses
        # to open; it would drop an ``<img/>`` without a word.
        converter = ContentConverter
        yield "paragraph", converter.sanitize_html(
            str(text), converter.BLOCK_ALLOWED_TAGS, converter.BLOCK_ALLOWED_ATTRIBUTES
        )


@contextmanager
def delete_files_on_error() -> Iterator[list[Any]]:
    """Yield a list for new images; if the post fails, delete their files.

    Use it inside the transaction, which rolls back the rows: an error after the commit, for
    example in an ``on_commit`` callback, must not take the files of a published post.
    """
    images: list[Any] = []
    try:
        yield images
    except Exception:
        for image in images:
            image.file.storage.delete(image.file.name)
        raise
