"""
Content converters for micropub to django-cast StreamField.

This module provides utilities to convert various micropub content types
into appropriate Wagtail StreamField blocks.
"""

import re
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote, urlencode, urlunsplit

import nh3
from bs4 import BeautifulSoup, NavigableString, Tag
from django.utils.html import escape

URL_SCHEMES = {"http", "https", "mailto"}


class ContentConverter:
    """Convert micropub content to StreamField blocks."""

    # Allowed HTML tags for rich text content
    ALLOWED_TAGS = [
        "p",
        "br",
        "strong",
        "em",
        "b",
        "i",
        "u",
        "a",
        "h2",
        "h3",
        "h4",
        "ul",
        "ol",
        "li",
        "blockquote",
        "pre",
        "code",
        "hr",
    ]

    ALLOWED_ATTRIBUTES = {
        "a": ["href", "title", "target", "rel"],
        "code": ["class"],
    }

    # Source HTML round trips and photo properties may include images. Apply
    # the same safe image policy during import and final block sanitization.
    BLOCK_ALLOWED_TAGS = [*ALLOWED_TAGS, "img"]
    BLOCK_ALLOWED_ATTRIBUTES = {**ALLOWED_ATTRIBUTES, "img": ["src", "alt"]}

    @staticmethod
    def sanitize_html(html: str, tags: list[str], attributes: dict[str, list[str]]) -> str:
        """Sanitize ``html`` with nh3 (a runtime dependency; there is no unsanitized fallback).

        Line breaks and rules are written as ``<br/>`` and ``<hr/>``: Wagtail's editor cannot open
        a stored ``<br>`` or ``<hr>``. nh3 escapes ``<`` in text and attribute values, so only real
        tags change.
        """
        return (
            nh3.clean(
                str(html),
                tags=set(tags),
                attributes={tag: set(attrs) for tag, attrs in attributes.items()},
                url_schemes=URL_SCHEMES,
                link_rel=None,
            )
            .replace("<br>", "<br/>")
            .replace("<hr>", "<hr/>")
        )

    def __init__(self):
        self.code_pattern = re.compile(r"```([^\s`]*)[ \t]*\n(.*?)\n```", re.DOTALL)

    def convert_content(self, content: str, properties: dict[str, list[Any]]) -> list[tuple[str, Any]]:
        """
        Convert micropub content to StreamField blocks.

        Args:
            content: The main content (HTML or plain text)
            properties: Full micropub properties for additional data

        Returns:
            List of (block_type, value) tuples for StreamField
        """
        blocks = []

        # Photos come first, as in a photo post.
        blocks.extend(self._convert_photos(properties.get("photo", []), properties.get("mp-photo-alt", [])))

        # Process main content
        if content:
            # Browsers submit form text with CRLF line endings.
            content = content.replace("\r\n", "\n").replace("\r", "\n")
            # Keep the explicit Micropub discriminator from the original properties.
            submitted = properties.get("content", [content])
            value = submitted[0] if submitted else content
            content_format = None
            if isinstance(value, dict):
                content_format = "html" if "html" in value else "text"
            blocks.extend(self._process_content(content, content_format))

        # Handle location if present
        location = properties.get("location", [])
        # An empty or whitespace-only plain label (e.g. a blank form field) means
        # "no location"; every other value, including malformed coordinates, is
        # formatted or refused.
        if location and not (isinstance(location[0], str) and not location[0].strip()):
            blocks.append(("paragraph", self._format_location(location[0])))

        # Every paragraph block is sanitized as the last step, whatever path produced
        # it (HTML, plain text, photo or location), so no unsanitized markup is stored.
        return [
            (
                (block_type, self.sanitize_html(value, self.BLOCK_ALLOWED_TAGS, self.BLOCK_ALLOWED_ATTRIBUTES))
                if block_type == "paragraph"
                else (block_type, value)
            )
            for block_type, value in blocks
        ]

    def _process_content(self, content: str, content_format: str | None = None) -> list[tuple[str, Any]]:
        """Process content and convert to appropriate blocks."""
        blocks = []

        # Detect if content is HTML
        if content_format == "html" or (content_format is None and self._is_html(content)):
            blocks.extend(self._convert_html_to_blocks(content))
        else:
            # Handle plain text with potential markdown-style code blocks
            blocks.extend(self._convert_plain_text_to_blocks(content))

        return blocks

    def _is_html(self, content: str) -> bool:
        """Check if content appears to be HTML."""
        html_indicators = ["<p>", "<br", "<div", "<h", "<ul", "<ol", "<blockquote", "<pre"]
        return any(indicator in content.lower() for indicator in html_indicators)

    def _convert_html_to_blocks(self, html: str) -> list[tuple[str, Any]]:
        """Convert HTML content to StreamField blocks."""
        blocks = []

        clean_html = self.sanitize_html(html, self.BLOCK_ALLOWED_TAGS, self.BLOCK_ALLOWED_ATTRIBUTES)
        soup = BeautifulSoup(clean_html, "html.parser")
        self._fit_editor_structure(soup)

        # Inline siblings belong to one paragraph; structural blocks flush it.
        inline_parts: list[str] = []

        def flush_inline():
            html = "".join(inline_parts)
            if html.strip():
                blocks.append(("paragraph", f"<p>{html}</p>"))
            inline_parts.clear()

        for element in soup.children:
            if isinstance(element, Tag):
                block = self._element_to_block(element)
                if block:
                    flush_inline()
                    blocks.append(block)
                else:
                    inline_parts.append(str(element))
            else:
                # BeautifulSoup has decoded entities: escape text before serializing.
                inline_parts.append(str(escape(str(element))))
        flush_inline()

        return blocks

    @staticmethod
    def _fit_editor_structure(soup: BeautifulSoup) -> None:
        """Rewrite HTML that Wagtail's editor cannot open or would tear apart.

        A list item outside a list is put into one. Paragraphs inside quotes and list items, as
        Markdown renderers write them, are replaced by their text with an empty line between them:
        the editor holds a quote or item as one line and would move its paragraphs behind it.
        """
        for item in soup.find_all("li"):
            if item.parent.name not in ("ul", "ol"):
                item.wrap(soup.new_tag("ul"))

        for paragraph in soup.select("blockquote p, li p"):
            for sibling in (paragraph.previous_sibling, paragraph.next_sibling):
                if isinstance(sibling, NavigableString) and not sibling.strip():
                    sibling.extract()
            # The editor joins the text of an item before and after a sublist.
            if paragraph.previous_sibling is not None and paragraph.previous_sibling.name != "br":
                paragraph.insert_before(soup.new_tag("br"), soup.new_tag("br"))
            following = paragraph.next_sibling
            if following is not None and following.name not in ("ul", "ol", "blockquote", "pre", "br"):
                paragraph.insert_after(soup.new_tag("br"), soup.new_tag("br"))
            paragraph.unwrap()

    def _element_to_block(self, element) -> tuple[str, Any] | None:
        """Convert a BeautifulSoup element to a StreamField block."""
        if element.name == "pre":
            # Code block; the CMS requires a language, and "text" renders like none.
            code_element = element.find("code")
            if code_element:
                language = "text"
                if code_element.get("class"):
                    # Extract language from class like 'language-python'
                    classes = code_element.get("class", [])
                    for cls in classes:
                        if cls.startswith("language-"):
                            language = cls[9:] or "text"
                            break

                return ("code", {"language": language, "source": code_element.get_text()})
            else:
                return ("code", {"language": "text", "source": element.get_text()})
        elif element.name in ["blockquote", "h2", "h3", "h4"]:
            # Convert block-level rich text elements preserving their markup
            return ("paragraph", str(element))
        elif element.name in ["p", "ul", "ol", "hr"]:
            # Rich text blocks
            return ("paragraph", str(element))

        return None

    def _convert_plain_text_to_blocks(self, text: str) -> list[tuple[str, Any]]:
        """Convert plain text to StreamField blocks."""
        blocks = []

        # First, extract code blocks
        parts = []
        last_end = 0

        for match in self.code_pattern.finditer(text):
            # Add text before code block
            if match.start() > last_end:
                parts.append(("text", text[last_end : match.start()]))  # noqa: E203

            # Add code block
            language = match.group(1) or "text"
            code = match.group(2)
            parts.append(("code", {"language": language, "source": code}))

            last_end = match.end()

        # Add remaining text
        if last_end < len(text):
            parts.append(("text", text[last_end:]))

        # Process parts
        for part_type, content in parts:
            if part_type == "code":
                blocks.append(("code", content))
            else:
                # Split text into paragraphs
                paragraphs = content.strip().split("\n\n")
                for para in paragraphs:
                    if para.strip():
                        # Check if it's a heading (starts with #)
                        if para.startswith("#"):
                            heading_match = re.match(r"^(#{1,4})\s+(.+)$", para)
                            if heading_match:
                                level = min(max(len(heading_match.group(1)), 2), 4)
                                heading_text = heading_match.group(2)
                                blocks.append(("paragraph", f"<h{level}>{escape(heading_text)}</h{level}>"))
                                continue

                        # Regular paragraph
                        # Convert line breaks to <br>
                        formatted_para = escape(para.strip()).replace("\n", "<br>")
                        blocks.append(("paragraph", f"<p>{formatted_para}</p>"))

        return blocks

    @staticmethod
    def _photo_url_and_alt(photo: Any, form_alt: str) -> tuple[str, str] | None:
        """Return the URL and alternative text of one ``photo`` value, or ``None`` for a blank one.

        Micropub sends a photo as a URL string (form-encoded clients name its
        alternative text in ``mp-photo-alt`` at the same position) or, in JSON,
        as ``{"value": url, "alt": text}``. Any other shape raises ``ValueError``
        (``400 invalid_request``) instead of dropping the photo. The message is
        fixed text: it never quotes the submission.
        """
        if isinstance(photo, str):
            url, alt = photo, form_alt
        elif isinstance(photo, dict) and isinstance(photo.get("value"), str) and set(photo) <= {"value", "alt"}:
            url, alt = photo["value"], photo.get("alt", form_alt)
            if not isinstance(alt, str):
                raise ValueError("Photo alternative text must be text")
        else:
            raise ValueError("Photo must be a URL or an object with value and alt")
        if not url.strip():
            return None
        return url, alt

    def _convert_photos(self, photos: list[Any], photo_alts: list[Any]) -> list[tuple[str, Any]]:
        """Convert photo URLs to image paragraphs with their alternative text.

        A photo without alternative text gets an empty ``alt``, so screen readers
        skip it instead of announcing a made-up description.
        """
        if not isinstance(photo_alts, list) or not all(isinstance(alt, str) for alt in photo_alts):
            raise ValueError("Photo alternative texts must be a list of text")
        blocks = []
        for index, photo in enumerate(photos):
            # A photo without alternative text at its position gets an empty one.
            form_alt = photo_alts[index] if index < len(photo_alts) else ""
            url_and_alt = self._photo_url_and_alt(photo, form_alt)
            if url_and_alt is None:
                continue
            url, alt = url_and_alt
            # The image stays at its source URL; nothing is downloaded.
            blocks.append(("paragraph", f'<p><img src="{escape(url)}" alt="{escape(alt)}"></p>'))
        return blocks

    @staticmethod
    def _location_coordinate(value: Any, limit: int) -> str:
        """Admit finite decimal coordinates without rounding across a range edge."""
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError("Location coordinates are invalid")
        text = str(value).strip()
        # Bound the text and the exponent so fixed-point output stays short
        # (``0e-100000000`` would otherwise expand to a 100 MB string).
        if len(text) > 32 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text):
            raise ValueError("Location coordinates are invalid")
        try:
            coordinate = Decimal(text)
            valid = (
                coordinate.is_finite()
                and -32 <= int(coordinate.as_tuple().exponent) <= 32
                and -limit <= coordinate <= limit
            )
        except InvalidOperation:
            valid = False
        if not valid:
            raise ValueError("Location coordinates are invalid")
        # Fixed-point notation, so tiny values never render as e.g. ``1E-7``.
        return format(coordinate, "f")

    def _format_location(self, location: Any) -> str:
        """Format supported location shapes, refusing malformed coordinates."""
        name = None
        if isinstance(location, dict):
            if "latitude" in location or "longitude" in location:
                lat, lon = location.get("latitude"), location.get("longitude")
                name = location.get("name")
            else:
                props = location.get("properties")
                if not isinstance(props, dict):
                    raise ValueError("Location coordinates are invalid")
                latitudes, longitudes = props.get("latitude"), props.get("longitude")
                if (
                    not isinstance(latitudes, list)
                    or not latitudes
                    or not isinstance(longitudes, list)
                    or not longitudes
                ):
                    raise ValueError("Location coordinates are invalid")
                lat, lon = latitudes[0], longitudes[0]
                names = props.get("name", [])
                name = names[0] if isinstance(names, list) and names else None
        elif isinstance(location, str):
            if not location.startswith("geo:"):
                return f"<p>📍 {escape(location)}</p>"
            parts = location[4:].split(",")
            if len(parts) < 2:
                raise ValueError("Location coordinates are invalid")
            lat, lon = parts[0], parts[1].split(";")[0]
            name = "Location"
        else:
            raise ValueError("Location coordinates are invalid")

        lat = self._location_coordinate(lat, 90)
        lon = self._location_coordinate(lon, 180)
        if name is None:
            name = f"{lat}, {lon}"
        url = urlunsplit(
            (
                "https",
                "www.openstreetmap.org",
                "/",
                urlencode({"mlat": lat, "mlon": lon}),
                quote(f"map=15/{lat}/{lon}", safe="=/"),
            )
        )
        return f'<p>📍 <a href="{escape(url)}">{escape(name)}</a></p>'
