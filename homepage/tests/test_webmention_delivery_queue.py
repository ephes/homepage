"""
Publishing a post queues its outgoing webmentions on the ``cast_transcripts``
worker; the publishing request contacts no other server.
"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from unittest.mock import patch

import httpx
import pytest
from cast.models import Blog, Post
from django.core.management import call_command
from django.db import connection
from django_tasks_db.backend import DatabaseBackend
from django_tasks_db.models import DBTaskResult
from wagtail.models import Locale, Page, PageViewRestriction, Site

from homepage.core import webmention_integration
from homepage.core.webmention_tasks import enqueue_webmention_delivery

HOST = "webmention.test"
SOURCE = f"http://{HOST}/blogs/blog/linking-post/"
TASK_PATH = "homepage.core.webmention_tasks.deliver_webmentions"
BODY = json.dumps(
    [
        {
            "type": "overview",
            "value": [{"type": "paragraph", "value": '<p>See <a href="https://external.test/article">this</a>.</p>'}],
        }
    ]
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("no test may contact another server")

    monkeypatch.setattr(httpx.Client, "send", refuse)


@pytest.fixture
def post(db):
    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    home = root.add_child(instance=Page(title="Home", slug="webmention-home"))
    Site.objects.all().delete()
    Site.objects.create(hostname=HOST, port=80, root_page=home, is_default_site=True)
    blog = home.add_child(instance=Blog(title="Blog", slug="blog"))
    return blog.add_child(instance=Post(title="Linking post", slug="linking-post", body=BODY, live=False))


@pytest.fixture
def sent():
    """Record the source URL of every delivery instead of sending it."""
    sources = []

    def send_webmentions(self, source_url, html_content):
        assert "https://external.test/article" in html_content
        sources.append(source_url)
        return []

    with (
        patch("indieweb.senders.WebmentionSender.send_webmentions", send_webmentions),
        patch("homepage.core.webmention_integration.WebmentionSender", None),
    ):
        yield sources


@pytest.fixture
def publish(django_capture_on_commit_callbacks):
    def publish(post, revision=None):
        with django_capture_on_commit_callbacks(execute=True):
            revision = revision or Post.objects.get(pk=post.pk).save_revision()
            revision.publish()
        return revision

    return publish


@pytest.fixture
def run_worker(monkeypatch):
    """Run the ``cast_transcripts`` database worker until its queue is empty."""
    # Between tasks the worker closes old connections; inside the test transaction
    # that would close the test's own connection.
    monkeypatch.setattr("django_tasks_db.management.commands.db_worker.close_old_connections", lambda: None)

    def run():
        # The worker is a process of its own: no publication has loaded the models there.
        monkeypatch.setattr(webmention_integration, "Post", None)
        monkeypatch.setattr(webmention_integration, "Episode", None)
        call_command("db_worker", "--backend", "cast_transcripts", "--batch", "--no-startup-delay")
        assert not DBTaskResult.objects.failed().exists()

    return run


def queued():
    return DBTaskResult.objects.filter(task_path=TASK_PATH)


def test_publishing_only_queues_and_the_worker_sends_once(post, sent, publish, run_worker):
    revision = publish(post)

    assert Post.objects.get(pk=post.pk).live
    assert sent == []
    task = queued().get()
    assert task.backend_name == "cast_transcripts"
    assert task.args_kwargs == {"args": [post.pk, revision.pk, "default"], "kwargs": {}}

    run_worker()
    run_worker()

    assert sent == [SOURCE]


def test_repeated_publication_before_the_worker_runs_sends_once(post, sent, publish, run_worker):
    publish(post)
    publish(post)
    latest = publish(post)
    # Unpublishing and publishing the same revision again must not add a second delivery.
    Post.objects.get(pk=post.pk).unpublish()
    publish(post, revision=latest)

    run_worker()

    assert sent == [SOURCE]


def test_publishing_again_after_the_delivery_sends_again(post, sent, publish, run_worker):
    revision = publish(post)
    run_worker()
    publish(post, revision=revision)
    run_worker()

    assert sent == [SOURCE, SOURCE]


def test_draft_queues_nothing(post, sent, run_worker, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        post.save_revision()

    assert not queued().exists()


@pytest.mark.parametrize("change", ["unpublish", "restrict", "delete"])
def test_post_withdrawn_before_the_worker_runs_sends_nothing(post, sent, publish, run_worker, change):
    publish(post)
    page = Post.objects.get(pk=post.pk)
    if change == "unpublish":
        page.unpublish()
    elif change == "restrict":
        PageViewRestriction.objects.create(page=page, restriction_type=PageViewRestriction.LOGIN)
    else:
        page.delete()

    run_worker()

    assert sent == []


def test_queue_failure_keeps_the_publication(post, sent, publish, caplog):
    with patch("django_tasks_db.backend.DatabaseBackend.enqueue", side_effect=RuntimeError("SECRET-MARKER")):
        publish(post)

    assert Post.objects.get(pk=post.pk).live
    assert sent == []
    messages = [record.getMessage() for record in caplog.records if record.name.startswith("homepage")]
    assert messages == [f"Webmention delivery could not be queued for page {post.pk}: RuntimeError"]
    assert "SECRET-MARKER" not in caplog.text


@pytest.mark.django_db(transaction=True)
def test_simultaneous_publications_of_a_revision_queue_one_delivery(post, monkeypatch):
    revision = post.save_revision()
    enqueue = DatabaseBackend.enqueue
    both_enqueue = threading.Barrier(2)

    def enqueue_together(self, *args, **kwargs):
        # Without a lock both threads get here before either has stored its task.
        with suppress(threading.BrokenBarrierError):
            both_enqueue.wait(timeout=1)
        return enqueue(self, *args, **kwargs)

    monkeypatch.setattr(DatabaseBackend, "enqueue", enqueue_together)

    def queue():
        try:
            enqueue_webmention_delivery(post.pk, revision.pk, "default")
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        for future in [pool.submit(queue) for _ in range(2)]:
            future.result()

    assert queued().count() == 1
