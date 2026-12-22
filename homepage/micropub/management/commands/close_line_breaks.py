"""Close the line breaks (``<br>`` to ``<br/>``) of stored posts so that the CMS can open them.

Older versions of the Micropub converter stored ``<br>``, on which Wagtail's editor
fails. The command changes only that tag, only in text blocks, on the page and in its
latest revision (the one the editor opens). See docs/indieweb.rst.
"""

import json
import os
from collections.abc import Iterator
from typing import Any

from cast.models import Post
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import TextField
from django.db.models.functions import Cast
from wagtail.models import Revision


def text_blocks(body: Any) -> Iterator[tuple[list[int], dict[str, Any]]]:
    """Yield the position and the raw data of every text block of a stored post body."""
    for section_index, section in enumerate(body if isinstance(body, list) else []):
        blocks = section.get("value") if isinstance(section, dict) else None
        for block_index, block in enumerate(blocks if isinstance(blocks, list) else []):
            if isinstance(block, dict) and block.get("type") == "paragraph" and isinstance(block.get("value"), str):
                yield [section_index, block_index], block


def close(html: str) -> str:
    return html.replace("<br>", "<br/>")


def count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


class StoredBody:
    """The stored JSON of a post body, on the page (``revision`` is ``None``) or in a revision.

    ``Post.body`` drops blocks of types the StreamField no longer defines, so it is not used.
    """

    def __init__(self, page: int, revision: Revision | None = None) -> None:
        self.page = page
        self.revision = revision
        if revision is None:
            raw = Post.objects.annotate(raw=Cast("body", TextField())).values_list("raw", flat=True).get(pk=page)
        else:
            raw = revision.content.get("body")
        self.body = json.loads(raw) if raw else []

    def save(self) -> None:
        if self.revision is None:
            Post.objects.filter(pk=self.page).update(body=self.body)
        else:
            content = {**self.revision.content, "body": json.dumps(self.body)}
            Revision.objects.filter(pk=self.revision.pk).update(content=content)


class Command(BaseCommand):
    help = "Store <br> in the text blocks of posts as <br/>. Dry run unless --apply is given."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write the change. Without it, only count.")
        parser.add_argument("--backup", metavar="FILE", help="New file for the previous text; required with --apply.")
        parser.add_argument("--restore", metavar="FILE", help="Put the text from a --backup file back.")

    def handle(self, *args, **options):
        if options["restore"]:
            if options["backup"]:
                raise CommandError("--backup and --restore exclude each other")
            return self.restore(options["restore"], options["apply"])
        if options["apply"] and not options["backup"]:
            raise CommandError("--apply needs --backup FILE")
        self.close_all(options["backup"], options["apply"])

    @transaction.atomic
    def close_all(self, backup: str | None, apply: bool) -> None:
        changes: list[dict[str, Any]] = []
        breaks = 0
        for page, latest in Post.objects.select_for_update().order_by("pk").values_list("pk", "latest_revision_id"):
            stored = [StoredBody(page)]
            stored += [StoredBody(page, revision) for revision in Revision.objects.filter(pk=latest)]
            for item in stored:
                before = len(changes)
                for position, block in text_blocks(item.body):
                    html = block["value"]
                    if "<br>" not in html:
                        continue
                    breaks += html.count("<br>")
                    revision_id = item.revision and item.revision.pk
                    changes.append(
                        {
                            "page": page,
                            "revision": revision_id,
                            "position": position,
                            "id": block.get("id"),
                            "html": html,
                        }
                    )
                    block["value"] = close(html)
                if apply and len(changes) > before:
                    item.save()
        if apply:
            # Inside the transaction: without the file nothing is changed.
            self.write_backup(backup, changes)
        published = len({change["page"] for change in changes if change["revision"] is None})
        latest = len({change["page"] for change in changes if change["revision"] is not None})
        self.stdout.write(
            f"{'Changed' if apply else 'Would change'} {breaks} <br> in {count(len(changes), 'text block')} "
            f"of {count(len({change['page'] for change in changes}), 'post')} "
            f"(published text: {published}, latest revision: {latest})"
        )

    @staticmethod
    def write_backup(path: str, changes: list[dict[str, Any]]) -> None:
        try:
            # The text may belong to private posts.
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError as exc:
            raise CommandError(f"Cannot create the backup file: {exc.strerror}") from exc
        with open(descriptor, "w", encoding="utf-8") as file:
            json.dump(changes, file, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())

    @transaction.atomic
    def restore(self, path: str, apply: bool) -> None:
        try:
            with open(path, encoding="utf-8") as file:
                changes = json.load(file)
        except (OSError, ValueError) as exc:
            raise CommandError(f"Cannot read the backup file: {type(exc).__name__}") from exc
        restored = []
        # Saving a page locks its row, so the text cannot change before the end.
        locked = set(
            Post.objects.select_for_update()
            .filter(pk__in={change["page"] for change in changes})
            .values_list("pk", flat=True)
        )
        for change in changes:
            revision = Revision.objects.filter(pk=change["revision"]).first()
            if change["page"] not in locked or (change["revision"] is not None and revision is None):
                continue
            stored = StoredBody(change["page"], revision)
            for position, block in text_blocks(stored.body):
                same_block = position == change["position"] and block.get("id") == change["id"]
                if same_block and block["value"] == close(change["html"]):
                    block["value"] = change["html"]
                    restored.append(change["page"])
                    if apply:
                        stored.save()
        self.stdout.write(
            f"{'Restored' if apply else 'Would restore'} {count(len(restored), 'text block')} "
            f"of {count(len(set(restored)), 'post')}, {len(changes) - len(restored)} changed since"
        )
