"""
Webmention work that runs in the ``cast_transcripts`` worker.

Received: django-indieweb stores a received Webmention and hands its id to
``INDIEWEB_WEBMENTION_ENQUEUE``. Fetching and parsing the source page then runs
in the worker instead of in the web request.

Outgoing: publishing a post queues its delivery
(``homepage.core.webmention_integration``), so publishing does not wait for the
servers the post links to.
"""

import sys

from django.db import transaction
from django_tasks import task
from django_tasks_db.models import DBTaskResult
from indieweb.processors import process_queued_webmention
from wagtail.models import Page

from homepage.core import webmention_integration


@task(backend="cast_transcripts")
def process_webmention(webmention_id: int) -> None:
    process_queued_webmention(webmention_id)


def enqueue_webmention(webmention_id: int) -> None:
    process_webmention.enqueue(webmention_id)


@task(backend="cast_transcripts")
def deliver_webmentions(page_id: int, live_revision_id: int | None, database: str) -> None:
    webmention_integration._deliver_webmentions(page_id, live_revision_id, database)
    # The worker is long-lived and its output is a pipe: show the results now.
    sys.stdout.flush()


def enqueue_webmention_delivery(page_id: int, live_revision_id: int | None, database: str) -> None:
    """Queue one delivery unless the same one still waits for the worker.

    Publishing the same revision again while its delivery waits must not send
    twice. The waiting task reads the page when it starts, so it covers both. A
    task that already runs does not count: publishing again after the delivery
    started sends again, and a killed worker leaves its task running forever.
    """
    args = [page_id, live_revision_id, database]
    waiting = DBTaskResult.objects.ready().filter(
        backend_name=deliver_webmentions.backend,
        task_path=deliver_webmentions.module_path,
        args_kwargs={"args": args, "kwargs": {}},
    )
    with transaction.atomic(using=database):
        # Simultaneous publications of the page take turns here.
        Page.objects.using(database).select_for_update().filter(pk=page_id).values_list("pk").first()
        if not waiting.exists():
            deliver_webmentions.enqueue(*args)
