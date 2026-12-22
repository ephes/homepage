"""Keep photos in text blocks when the CMS opens and saves them.

Wagtail's editor knows no ``<img>``: it fails on one that is not closed and drops a closed one.
It gets each photo as one fixed character that carries the stored HTML, and saving writes that
HTML back. A link around a photo goes with it, because a character cannot be a link and a photo.
"""

from bs4 import BeautifulSoup, Tag
from draftjs_exporter import DOM
from wagtail.admin.rich_text import DraftailRichTextArea
from wagtail.admin.rich_text.converters.html_to_contentstate import KEEP_WHITESPACE, InlineEntityElementHandler

from .converters import ContentConverter

PHOTO_FEATURE = "photo"
PHOTO_ENTITY = "PHOTO"
# A single character: the cursor cannot get inside it and split the photo.
PLACEHOLDER = "🖼"
# Imported posts may have more than Micropub writes.
PHOTO_ATTRIBUTES = {
    **ContentConverter.BLOCK_ALLOWED_ATTRIBUTES,
    "img": [*ContentConverter.BLOCK_ALLOWED_ATTRIBUTES["img"], "title", "width", "height"],
}


class PhotoRichTextArea(DraftailRichTextArea):
    """Wagtail's rich text editor, able to open text with photos."""

    def format_value(self, value):
        if value and PHOTO_FEATURE in self.features and "<img" in str(value).lower():
            value = wrap_photos(str(value))
        return super().format_value(value)


def wrap_photos(html: str) -> str:
    """Replace each photo, or the link around it, by a ``<photo>`` element with its HTML."""
    soup = BeautifulSoup(html, "html.parser")
    for element in soup.find_all(_is_photo):
        element.replace_with(soup.new_tag("photo", html=str(element)))
    return str(soup)


def _is_photo(tag: Tag) -> bool:
    if tag.name == "a":
        return tag.find("img") is not None
    return tag.name == "img" and tag.find_parent("a") is None


class PhotoElementHandler(InlineEntityElementHandler):
    mutability = "IMMUTABLE"

    def get_attribute_data(self, attrs):
        return {"html": attrs["html"]}

    def handle_starttag(self, name, attrs, state, contentstate):
        super().handle_starttag(name, attrs, state, contentstate)
        state.current_block.text += PLACEHOLDER
        state.leading_whitespace = KEEP_WHITESPACE


def photo_html(props):
    """Return a photo as HTML. It comes back from the browser, so it is sanitized again."""
    photo = ContentConverter.sanitize_html(
        props.get("html", ""), ContentConverter.BLOCK_ALLOWED_TAGS, PHOTO_ATTRIBUTES
    )
    # The character may be bold or italic.
    character = DOM.render(DOM.create_element("fragment", {}, props["children"]))
    return DOM.parse_html(character.replace(PLACEHOLDER, photo))
