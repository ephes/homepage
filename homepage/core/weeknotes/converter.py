from __future__ import annotations

import html
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup, NavigableString, Tag
from bs4.element import PageElement, PreformattedString
from django.core.exceptions import ValidationError

from .blocks import WeeknoteLinksBlock

HEADING_ALIASES = {
    "articles": "articles",
    "software": "software",
    "open source": "software",
    "videos": "videos",
    "youtube": "videos",
    "lectures": "videos",
    "podcasts": "podcasts",
    "mastodon": "social",
    "twitter": "social",
    "mastodon / twitter": "social",
    "weeknotes": "weeknotes",
    "weeklogs": "weeknotes",
    "books": "books",
    "papers": "papers",
    "links": "links",
}
AMBIGUOUS_HEADINGS = {"podcasts / videos", "videos / podcasts"}
ALLOWED_DESCRIPTION_TAGS = {"a", "b", "strong", "i", "em", "code"}
EMPTY_PREFIX_TAGS = {"b", "strong", "i", "em", "code", "span", "br"}
SEPARATOR_RE = re.compile(r"^(?:\s|&nbsp;)*(?:[|]|[-–—])(?:\s|&nbsp;)*")


@dataclass
class ConversionWarning:
    message: str
    heading: str = ""


@dataclass
class OverviewConversion:
    blocks: list[dict[str, Any]]
    changed: bool
    converted_sections: int = 0
    warnings: list[ConversionWarning] = field(default_factory=list)


@dataclass
class BodyConversion:
    body: list[dict[str, Any]]
    changed: bool
    converted_sections: int = 0
    warnings: list[ConversionWarning] = field(default_factory=list)


def convert_body(body: list[dict[str, Any]]) -> BodyConversion:
    """Convert legacy weeknote link sections in overview blocks."""
    changed = False
    converted_sections = 0
    warnings: list[ConversionWarning] = []
    converted_body: list[dict[str, Any]] = []

    for section in body:
        if section.get("type") != "overview" or not isinstance(section.get("value"), list):
            converted_body.append(section)
            continue
        conversion = convert_overview_blocks(section["value"])
        warnings.extend(conversion.warnings)
        converted_sections += conversion.converted_sections
        if conversion.changed:
            changed = True
            converted_section = dict(section)
            converted_section["value"] = conversion.blocks
            converted_body.append(converted_section)
        else:
            converted_body.append(section)

    return BodyConversion(
        body=converted_body,
        changed=changed,
        converted_sections=converted_sections,
        warnings=warnings,
    )


def convert_overview_blocks(blocks: list[dict[str, Any]]) -> OverviewConversion:
    converted: list[dict[str, Any]] = []
    changed = False
    converted_sections = 0
    warnings: list[ConversionWarning] = []

    for block in blocks:
        if block.get("type") != "paragraph" or not isinstance(block.get("value"), str):
            converted.append(block)
            continue
        paragraph_conversion = convert_paragraph_html(block["value"])
        warnings.extend(paragraph_conversion.warnings)
        converted_sections += paragraph_conversion.converted_sections
        if paragraph_conversion.changed:
            changed = True
            converted.extend(paragraph_conversion.blocks)
        else:
            converted.append(block)

    return OverviewConversion(
        blocks=converted,
        changed=changed,
        converted_sections=converted_sections,
        warnings=warnings,
    )


# ASCII whitespace as defined by HTML; ``str.strip()`` would also remove U+00A0.
HTML_WHITESPACE = " \t\n\r\f"


def convert_paragraph_html(source_html: str) -> OverviewConversion:
    soup = BeautifulSoup(source_html, "html.parser")
    nodes = list(soup.contents)
    output: list[dict[str, Any]] = []
    pending_html: list[str] = []
    warnings: list[ConversionWarning] = []
    changed = False
    converted_sections = 0
    index = 0

    def flush_html() -> None:
        html_fragment = "".join(pending_html).strip(HTML_WHITESPACE)
        pending_html.clear()
        if html_fragment:
            output.append(_block("paragraph", html_fragment))

    def preserve_section() -> None:
        # Keep the heading, the list and the blank text between them verbatim.
        for position in range(index, next_index + 1):
            pending_html.append(_serialize_node(nodes[position]))

    while index < len(nodes):
        node = nodes[index]
        if _is_html_blank_text(node):
            if pending_html:
                pending_html.append(_serialize_node(node))
            index += 1
            continue

        next_index, next_node = _next_meaningful_node(nodes, index + 1) if _is_heading(node) else (-1, None)
        if isinstance(node, Tag) and isinstance(next_node, Tag) and next_node.name == "ul":
            heading = _normalized_text(node)
            if heading.lower() in AMBIGUOUS_HEADINGS:
                preserve_section()
                warnings.append(ConversionWarning("Ambiguous link heading preserved.", heading=heading))
                index = next_index + 1
                continue
            category = HEADING_ALIASES.get(heading.lower())
            if category is None:
                pending_html.append(_serialize_node(node))
                index += 1
                continue

            # The structured block generates its heading and list, so their
            # attributes and any markup inside the heading would be lost.
            heading_warning = None
            if _has_fragment_target(node) or _has_fragment_target(next_node):
                heading_warning = "Link section has a fragment anchor that the structured block cannot keep."
            elif node.attrs or next_node.attrs:
                heading_warning = "Link heading or list has attributes that the structured block cannot keep."
            elif _has_markup(node):
                heading_warning = "Link heading has markup that the category heading cannot keep."
            if heading_warning:
                preserve_section()
                warnings.append(ConversionWarning(heading_warning, heading=heading))
                index = next_index + 1
                continue

            section = _convert_list(next_node, category=category, heading=heading)
            if section.warnings:
                preserve_section()
                warnings.extend(section.warnings)
                index = next_index + 1
                continue
            try:
                prepared_items = _prepared_weeknote_links(section.items)
            except ValidationError:
                preserve_section()
                warnings.append(ConversionWarning("List section failed structured block validation.", heading=heading))
                index = next_index + 1
                continue

            # One block per source section: a block renders its items grouped
            # in the fixed category order, so merging adjacent sections would
            # reorder them and drop a repeated heading.
            flush_html()
            output.append(_block("weeknote_links", prepared_items))
            changed = True
            converted_sections += 1
            index = next_index + 1
            continue

        pending_html.append(_serialize_node(node))
        index += 1

    flush_html()

    if not changed:
        return OverviewConversion(blocks=[], changed=False, warnings=warnings)
    return OverviewConversion(
        blocks=output,
        changed=True,
        converted_sections=converted_sections,
        warnings=warnings,
    )


@dataclass
class _ListConversion:
    items: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[ConversionWarning] = field(default_factory=list)


def _convert_list(ul: Tag, *, category: str, heading: str) -> _ListConversion:
    items: list[dict[str, Any]] = []
    warnings: list[ConversionWarning] = []
    # Only <li> children become link items. Anything else directly inside the
    # list (text, another element, a comment) has no structured field, so the
    # whole section is preserved instead of dropping that content.
    for child in ul.children:
        if isinstance(child, PreformattedString):
            return _ListConversion(
                warnings=[ConversionWarning("List section has a comment outside list items.", heading=heading)]
            )
        if isinstance(child, NavigableString):
            if _is_html_blank_text(child):
                continue
            return _ListConversion(
                warnings=[ConversionWarning("List section has text outside list items.", heading=heading)]
            )
        if isinstance(child, Tag) and child.name != "li":
            return _ListConversion(
                warnings=[
                    ConversionWarning(
                        f"List section has a <{child.name}> element outside list items.", heading=heading
                    )
                ]
            )

    list_items = [li for li in ul.find_all("li", recursive=False)]
    if not list_items:
        return _ListConversion(warnings=[ConversionWarning("List section has no direct list items.", heading=heading)])

    for li in list_items:
        item = _convert_list_item(li, category=category, heading=heading)
        if isinstance(item, ConversionWarning):
            warnings.append(item)
            continue
        items.append(item)
    return _ListConversion(items=items, warnings=warnings)


def _convert_list_item(li: Tag, *, category: str, heading: str) -> dict[str, Any] | ConversionWarning:
    if li.attrs:
        return ConversionWarning("List item has attributes that the structured block cannot keep.", heading=heading)

    primary_link = li.find("a")
    if primary_link is None or not primary_link.get("href"):
        return ConversionWarning("List item has no primary link.", heading=heading)

    if primary_link.attrs.keys() != {"href"}:
        return ConversionWarning(
            "List item primary link has attributes that the structured block cannot keep.", heading=heading
        )

    if _has_markup(primary_link):
        # ``title`` is plain text: an image, <code> or emphasis in the link would be lost.
        return ConversionWarning(
            "List item primary link has markup that the title field cannot keep.", heading=heading
        )

    prefix_html, after_html = _split_around_primary_link(li, primary_link)
    prefix = BeautifulSoup(prefix_html, "html.parser")
    prefix_text = prefix.get_text(" ", strip=True)
    title = primary_link.get_text(" ", strip=True)
    # Without text only empty formatting may go; an image or a comment would be lost.
    if (prefix_text and "<" in prefix_html) or any(
        type(node) is not NavigableString and node.name not in EMPTY_PREFIX_TAGS for node in prefix.descendants
    ):
        return ConversionWarning("List item has rich prefix before primary link.", heading=heading)
    if prefix_text:
        title = f"{prefix_text} {title}".strip()

    extracted_source = _extract_source(after_html)
    if isinstance(extracted_source, str):
        return ConversionWarning(extracted_source, heading=heading)
    source, source_url, rest_html = extracted_source
    description = _extract_description(rest_html)
    if description is None:
        return ConversionWarning("List item description uses unsupported rich markup.", heading=heading)

    return {
        "category": category,
        "kind": _kind_for_category(category),
        "title": title,
        "url": primary_link["href"],
        "source": source,
        "source_url": source_url,
        "description": description,
    }


def _serialize_node(node: PageElement) -> str:
    return node.output_ready() if isinstance(node, NavigableString) else str(node)


def _split_around_primary_link(li: Tag, primary_link: Tag) -> tuple[str, str]:
    before: list[str] = []
    after: list[str] = []
    seen_primary = False
    for child in li.contents:
        if child is primary_link:
            seen_primary = True
            continue
        if seen_primary:
            after.append(_serialize_node(child))
        else:
            before.append(_serialize_node(child))
    return "".join(before), "".join(after)


def _extract_source(after_html: str) -> tuple[str, str, str] | str:
    """Split a leading ``(source)`` off the text that follows the primary link.

    Returns ``(source, source_url, rest_html)``; ``source`` is empty when there
    is no leading parenthesized source. The structured item stores one plain
    source label and at most one source URL, so a source is only extracted when
    it is plain text or exactly one link with only an href. A warning string
    means the source is unclosed or cannot be represented in those fields.
    """
    soup = BeautifulSoup(after_html, "html.parser")
    contents = list(soup.contents)
    first_index = _first_nonblank_index(contents)
    if first_index is None:
        return "", "", after_html

    first = contents[first_index]
    if type(first) is not NavigableString or "(" not in str(first):
        return "", "", after_html

    before_open, source_text = str(first).split("(", 1)
    if before_open.strip():
        return "", "", after_html

    source_parts: list[str] = []
    depth = 1
    for index in range(first_index, len(contents)):
        node = contents[index]
        # Only plain text outside tags can delimit the source. In particular,
        # parentheses in a link's label or URL cannot close the outer group.
        if type(node) is not NavigableString:
            if not _has_balanced_parentheses(node.get_text()):
                return "List item source has parentheses that cross a link or markup boundary."
            source_parts.append(_serialize_node(node))
            continue
        text = source_text if index == first_index else str(node)
        for offset, char in enumerate(text):
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    break
        if depth == 0:
            source_parts.append(html.escape(text[:offset], quote=False))
            break
        source_parts.append(html.escape(text, quote=False))
    else:
        return "List item source has unbalanced parentheses."

    rest_start = offset + 1
    next_index = index + 1
    rest_parts = [_serialize_node(node) for node in contents[:first_index]]
    rest_parts.append(html.escape(text[rest_start:], quote=False))
    rest_parts.extend(_serialize_node(node) for node in contents[next_index:])
    source_html = "".join(source_parts)
    rest_html = "".join(rest_parts)
    source_soup = BeautifulSoup(source_html, "html.parser")
    meaningful = [node for node in source_soup.contents if not _is_blank_text(node)]
    if all(type(node) is NavigableString for node in meaningful):
        return source_soup.get_text(" ", strip=True), "", rest_html
    if len(meaningful) == 1:
        link = meaningful[0]
        if (
            isinstance(link, Tag)
            and link.name == "a"
            and link.get("href")
            and link.attrs.keys() == {"href"}
            and not _has_markup(link)
        ):
            return link.get_text(" ", strip=True), link["href"], rest_html
    return "List item source has several links, rich markup or attributes that the source fields cannot keep."


def _has_balanced_parentheses(text: str) -> bool:
    depth = 0
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _extract_description(rest_html: str) -> str | None:
    rest_html = SEPARATOR_RE.sub("", rest_html).strip()
    if not rest_html:
        return ""
    description_soup = BeautifulSoup(rest_html, "html.parser")
    if any(tag.name not in ALLOWED_DESCRIPTION_TAGS for tag in description_soup.find_all()):
        return None
    return f"<p>{description_soup.decode_contents().strip()}</p>"


def _prepared_weeknote_links(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    block = WeeknoteLinksBlock()
    value = block.clean(block.to_python(items))
    return block.get_prep_value(value)


def _block(block_type: str, value: Any) -> dict[str, Any]:
    return {"type": block_type, "value": value, "id": str(uuid.uuid4())}


def _is_heading(node: Any) -> bool:
    return isinstance(node, Tag) and node.name in {"h2", "h3"}


def _has_markup(node: Tag) -> bool:
    """Whether ``node`` holds anything but plain text (elements, comments, ...)."""
    return any(type(descendant) is not NavigableString for descendant in node.descendants)


def _is_blank_text(node: Any) -> bool:
    return type(node) is NavigableString and not node.strip()


def _is_html_blank_text(node: Any) -> bool:
    # Only collapsible HTML whitespace is blank between top-level nodes and
    # between list items; a nonbreaking or em space is visible content.
    return type(node) is NavigableString and not node.strip(HTML_WHITESPACE)


def _has_fragment_target(element: Tag) -> bool:
    """Return whether the element or anything inside it can be a URL fragment target."""
    if element.get("id") or (element.name == "a" and element.get("name")):
        return True
    return element.find(attrs={"id": True}) is not None or element.find("a", attrs={"name": True}) is not None


def _next_meaningful_node(nodes: list[Any], start: int) -> tuple[int, Any | None]:
    for index in range(start, len(nodes)):
        node = nodes[index]
        if not _is_html_blank_text(node):
            return index, node
    return -1, None


def _first_nonblank_index(nodes: list[Any]) -> int | None:
    # A whitespace-only comment before the parenthesized source does not hide
    # the source; it stays in the description HTML.
    for index, node in enumerate(nodes):
        if not (isinstance(node, NavigableString) and not str(node).strip()):
            return index
    return None


def _normalized_text(node: Tag) -> str:
    return html.unescape(node.get_text(" ", strip=True)).strip()


def _kind_for_category(category: str) -> str:
    return {
        "articles": "article",
        "videos": "video",
        "podcasts": "podcast_episode",
        "social": "social_post",
    }.get(category, "link")
