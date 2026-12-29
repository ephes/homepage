import json
import logging
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from cast.models import Blog, Post
from django.core.cache import cache, caches
from django.db import transaction
from django.test import override_settings
from django.urls import get_urlconf, set_urlconf
from wagtail.models import Locale, Page, PageViewRestriction, Site
from wagtail.models.sites import SITE_ROOT_PATHS_CACHE_KEY, SITE_ROOT_PATHS_CACHE_VERSION

from homepage.core.webmention_integration import (
    _deliver_webmentions,
    _queue_webmentions,
    _send_webmentions_for,
    _uncached_site_root_paths,
    send_webmentions_on_publish,
)
from homepage.portfolio.hosts import PORTFOLIO_URLCONF


@pytest.fixture(autouse=True)
def deliver_without_a_worker(settings):
    """Run the queued delivery at once; the queue has its own tests (test_webmention_delivery_queue.py)."""
    settings.TASKS = {
        **settings.TASKS,
        "cast_transcripts": {"BACKEND": "django_tasks.backends.immediate.ImmediateBackend"},
    }


@pytest.fixture
def mock_page_with_post():
    """Create a mock Page instance with a Post as specific."""
    # Create the Post mock
    post = Mock(spec=Post)
    post.get_full_url.return_value = "https://example.com/post/test-post"
    post.pk = 23
    post._state = SimpleNamespace(db="default")

    # Mock the get_description method
    post.get_description.return_value = "<p>This is a test post with a <a href='https://external.com'>link</a>.</p>"

    # Create the Page mock with specific returning the post
    page = Mock()
    page.specific = post

    with (
        patch("homepage.core.webmention_integration._committed_public_post", return_value=post),
        # The mocked post resolves its own URL; no site root paths are read.
        patch("homepage.core.webmention_integration._uncached_site_root_paths", return_value=[]),
    ):
        yield page


@pytest.fixture
def mock_webmention_sender():
    """Mock the WebmentionSender class."""
    with patch("homepage.core.webmention_integration.WebmentionSender") as mock_class:
        mock_instance = Mock()
        mock_instance.send_webmentions.return_value = [
            {"target": "https://external.com", "success": True, "response": "Success"}
        ]
        mock_instance.extract_urls.return_value = mock_instance.select_target_urls.return_value = []
        mock_class.return_value = mock_instance
        yield mock_class


class TestWebmentionIntegration:
    def test_send_webmentions_on_publish_success(self, mock_page_with_post, mock_webmention_sender):
        """Test successful webmention sending for a published post."""
        _send_webmentions_for(mock_page_with_post.specific)

        # Get the post from the page
        post = mock_page_with_post.specific

        # The source URL is checked before and after rendering.
        assert post.get_full_url.call_count == 2

        # Verify get_description was called with correct parameters
        # We don't check the exact request object, just that the method was called with the right params
        assert post.get_description.called
        call_kwargs = post.get_description.call_args.kwargs
        assert call_kwargs["render_detail"] is True
        assert call_kwargs["escape_html"] is False
        assert call_kwargs["remove_newlines"] is False

        # Verify WebmentionSender was used correctly
        mock_webmention_sender.assert_called_once()
        mock_instance = mock_webmention_sender.return_value
        mock_instance.send_webmentions.assert_called_once_with(
            source_url="https://example.com/post/test-post",
            html_content="<p>This is a test post with a <a href='https://external.com'>link</a>.</p>",
        )

    def test_send_webmentions_on_non_post_instance(self, blog, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks() as callbacks:
            send_webmentions_on_publish(sender=Blog, instance=blog, revision=None)

        assert not deliveries(callbacks)

    def test_send_webmentions_with_no_links(self, mock_page_with_post, mock_webmention_sender):
        """Test behavior when post has no external links."""
        # Mock get_description to return content with no links
        post = mock_page_with_post.specific
        post.get_description.return_value = "<p>This is a test post with no links.</p>"

        # Mock WebmentionSender to return empty results
        mock_instance = mock_webmention_sender.return_value
        mock_instance.send_webmentions.return_value = []

        _send_webmentions_for(post)

        # Verify the process completed without errors
        mock_instance.send_webmentions.assert_called_once()

    @patch("homepage.core.webmention_integration.print")
    def test_send_webmentions_logs_results(self, mock_print, mock_page_with_post, mock_webmention_sender):
        """Test that results are logged correctly."""
        # Mock WebmentionSender to return mixed results
        mock_instance = mock_webmention_sender.return_value
        mock_instance.send_webmentions.return_value = [
            {"target": "https://external1.com", "success": True, "response": "Success"},
            {"target": "https://external2.com", "success": False, "response": "Failed"},
            {"target": "https://external3.com", "success": True, "response": "Success"},
        ]

        _send_webmentions_for(mock_page_with_post.specific)

        # Verify logging
        mock_print.assert_called()

        # Get all print calls
        print_calls = [call[0][0] for call in mock_print.call_args_list]

        # Check summary message
        summary_call = print_calls[0]
        assert "2 successful, 1 failed" in summary_call
        assert "page 23:" in summary_call
        assert "https://example.com/post/test-post" not in summary_call

        # Check individual messages
        assert any("✓ Sent webmention to https://external1.com" in call for call in print_calls)
        assert any("✗ Failed to send to https://external2.com" in call for call in print_calls)
        assert any("✓ Sent webmention to https://external3.com" in call for call in print_calls)

    def test_target_diagnostics_escape_controls_and_bound_length(
        self, mock_page_with_post, mock_webmention_sender, capsys
    ):
        url_prefix = "https://private-user:private-password@external.test:8443/"
        url_suffix = "?token=private-query#private-fragment"
        long_target = url_prefix + "long/" + "x" * 4096 + url_suffix
        mock_webmention_sender.return_value.send_webmentions.return_value = [
            {"target": url_prefix + "café\x1b\x7f\x85\u2028\u202e" + url_suffix, "success": True},
            {"target": long_target, "success": False, "error": f"Failed to reach {long_target}"},
        ]

        _send_webmentions_for(mock_page_with_post.specific)

        output = capsys.readouterr().out
        summary, success, failure = output.splitlines()
        assert summary == "Webmentions sent for page 23: 1 successful, 1 failed"
        assert success == r"  ✓ Sent webmention to https://external.test:8443/café\x1b\x7f\x85\u2028\u202e"
        assert failure.startswith("  ✗ Failed to send to https://external.test:8443/long/")
        assert failure.endswith("... (error)")
        assert len(failure.removeprefix("  ✗ Failed to send to ").removesuffix(" (error)")) <= 256
        assert "private-" not in output

    def test_indieweb_not_installed(self, mock_page_with_post):
        """Test graceful handling when django-indieweb is not installed."""
        # Patch the import statement itself
        with patch("homepage.core.webmention_integration.WebmentionSender", None):
            with patch("builtins.__import__", side_effect=ImportError("No module named 'indieweb'")):
                # Should not raise an exception
                _send_webmentions_for(mock_page_with_post.specific)


# Publication through Wagtail, with real pages


HOST = "webmention.test"
LINKING_BODY = json.dumps(
    [
        {
            "type": "overview",
            "value": [{"type": "paragraph", "value": '<p>See <a href="https://external.test/article">this</a>.</p>'}],
        }
    ]
)


@pytest.fixture
def blog(db):
    return create_blog()


def create_blog():
    root = Page.get_first_root_node()
    if root is None:
        Locale.objects.get_or_create(language_code="en")
        root = Page.add_root(instance=Page(title="Root", slug="root"))
    home = root.add_child(instance=Page(title="Home", slug="webmention-home"))
    Site.objects.all().delete()
    Site.objects.create(hostname=HOST, port=80, root_page=home, is_default_site=True)
    return home.add_child(instance=Blog(title="Blog", slug="blog"))


@pytest.fixture
def outbound():
    """Record rendering and sending; nothing reaches the network."""
    calls = SimpleNamespace(rendered=[], sent=[], error=None)
    render = Post.get_description

    def get_description(self, *args, **kwargs):
        calls.rendered.append(self.pk)
        return render(self, *args, **kwargs)

    def send_webmentions(self, source_url, html_content):
        calls.sent.append((source_url, html_content))
        if calls.error is not None:
            raise calls.error
        return []

    with (
        patch.object(Post, "get_description", get_description),
        patch("indieweb.senders.WebmentionSender.send_webmentions", send_webmentions),
        patch("homepage.core.webmention_integration.WebmentionSender", None),
    ):
        yield calls


def draft_post(blog, slug="linking-post"):
    return blog.add_child(instance=Post(title=slug, slug=slug, body=LINKING_BODY, live=False))


def restrict(page):
    return PageViewRestriction.objects.create(page=page, restriction_type=PageViewRestriction.LOGIN)


@pytest.mark.parametrize(("per_host", "left_out"), [(2, "1 of 4"), (20, None)])
def test_links_beyond_the_limits_are_logged(blog, outbound, settings, caplog, per_host, left_out):
    settings.INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST = per_host
    links = [
        "https://a.test/1",
        "https://a.test/2",
        "https://a.test/3",
        "https://b.test/",
        f"http://{HOST}/own/",
        "#here",
    ]
    text = "".join(f'<p><a href="{link}">x</a></p>' for link in links)
    post = draft_post(blog)
    post.body = json.dumps([{"type": "overview", "value": [{"type": "paragraph", "value": text}]}])
    post.save_revision().publish()
    post.refresh_from_db()

    _deliver_webmentions(post.pk, post.live_revision_id, "default")

    logged = [record.getMessage() for record in caplog.records if "left out" in record.getMessage()]
    assert len(outbound.sent) == 1
    assert [f"page {post.pk}: {left_out} external links" in message for message in logged] == (
        [True] if left_out else []
    )
    assert "a.test" not in "".join(logged)


def test_author_link_is_absolute_and_belongs_to_the_site_of_the_post(blog, outbound, client, settings):
    settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, HOST]
    blog.template_base_dir = "bootstrap5"
    blog.save()
    post = draft_post(blog)
    post.save_revision().publish()
    post.refresh_from_db()

    _deliver_webmentions(post.pk, post.live_revision_id, "default")
    feed = client.get("/blogs/blog/feed/rss.xml", HTTP_HOST=HOST).content.decode()

    # Another host would be told about every post.
    ((_, html_content),) = outbound.sent
    assert f'href="http://{HOST}/jochen/"' in html_content
    assert f'href="http://{HOST}/jochen/"' in feed.replace("&quot;", '"')


def test_the_site_allows_more_links_than_the_default(settings):
    assert settings.INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST == 20
    assert settings.INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE == 100


def deliveries(callbacks):
    """The scheduled webmention deliveries among the captured on-commit callbacks."""
    return [callback for callback in callbacks if getattr(callback, "func", None) is _queue_webmentions]


class TestPublicVisibility:
    def test_public_post_sends_once_after_commit(self, blog, outbound, django_capture_on_commit_callbacks):
        post = draft_post(blog)

        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            post.save_revision().publish()
            # Nothing is rendered or sent inside the publication itself.
            assert (outbound.rendered, outbound.sent) == ([], [])

        assert len(deliveries(callbacks)) == 1
        assert outbound.rendered == [post.pk]
        ((source_url, html_content),) = outbound.sent
        assert source_url == f"http://{HOST}/blogs/blog/linking-post/"
        assert "https://external.test/article" in html_content

    def test_publication_on_the_portfolio_host_announces_the_main_site_url(
        self, blog, outbound, django_capture_on_commit_callbacks
    ):
        """The CMS also runs on the portfolio host, whose URL configuration serves pages from ``/``."""
        post = draft_post(blog)
        set_urlconf(PORTFOLIO_URLCONF)
        try:
            with django_capture_on_commit_callbacks(execute=True):
                post.save_revision().publish()
            # The rest of the request keeps its own URL configuration.
            assert get_urlconf() == PORTFOLIO_URLCONF
        finally:
            set_urlconf(None)

        ((source_url, _),) = outbound.sent
        assert source_url == f"http://{HOST}/blogs/blog/linking-post/"

    @pytest.mark.parametrize("restricted", ["post", "blog"])
    def test_restricted_post_is_neither_rendered_nor_announced(
        self, blog, outbound, django_capture_on_commit_callbacks, restricted
    ):
        post = draft_post(blog)
        restrict(post if restricted == "post" else blog)

        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            post.save_revision().publish()

        assert Post.objects.get(pk=post.pk).live is True
        assert deliveries(callbacks) == []
        assert (outbound.rendered, outbound.sent) == ([], [])

    @pytest.mark.parametrize("restricted", ["post", "blog"])
    def test_publishing_after_the_restriction_is_removed_sends_once(
        self, blog, outbound, django_capture_on_commit_callbacks, restricted
    ):
        post = draft_post(blog)
        restriction = restrict(post if restricted == "post" else blog)
        with django_capture_on_commit_callbacks(execute=True):
            post.save_revision().publish()
        restriction.delete()

        with django_capture_on_commit_callbacks(execute=True):
            Post.objects.get(pk=post.pk).save_revision().publish()

        assert outbound.rendered == [post.pk]
        assert len(outbound.sent) == 1

    def test_cyclic_ancestor_alias_does_not_schedule_delivery(
        self, blog, outbound, django_capture_on_commit_callbacks
    ):
        post = draft_post(blog)
        source = blog.get_parent()
        # Restore a cycle without going through Wagtail's alias creation API.
        Page.objects.filter(pk=blog.pk).update(alias_of_id=source.pk)
        Page.objects.filter(pk=source.pk).update(alias_of_id=blog.pk)

        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            post.save_revision().publish()

        assert Post.objects.get(pk=post.pk).live is True
        assert deliveries(callbacks) == []
        assert (outbound.rendered, outbound.sent) == ([], [])

    def test_missing_ancestor_alias_source_does_not_schedule_delivery(
        self, blog, outbound, django_capture_on_commit_callbacks, monkeypatch
    ):
        post = draft_post(blog)
        source = blog.get_parent()
        Page.objects.filter(pk=blog.pk).update(alias_of_id=source.pk)
        page_queryset_class = type(Page.objects.all())
        original_get = page_queryset_class.get

        def get_after_source_disappears(queryset, *args, **kwargs):
            if queryset.model is Page and kwargs == {"pk": source.pk}:
                raise Page.DoesNotExist
            return original_get(queryset, *args, **kwargs)

        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            revision = post.save_revision()
            monkeypatch.setattr(page_queryset_class, "get", get_after_source_disappears)
            revision.publish()

        assert Post.objects.get(pk=post.pk).live is True
        assert deliveries(callbacks) == []
        assert (outbound.rendered, outbound.sent) == ([], [])

    def test_restriction_added_before_commit_stops_the_delivery(
        self, blog, outbound, django_capture_on_commit_callbacks
    ):
        post = draft_post(blog)

        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            post.save_revision().publish()
            restrict(blog)

        assert len(deliveries(callbacks)) == 1
        assert (outbound.rendered, outbound.sent) == ([], [])

    def test_post_unpublished_before_commit_is_not_announced(self, blog, outbound, django_capture_on_commit_callbacks):
        post = draft_post(blog)

        with django_capture_on_commit_callbacks(execute=True):
            post.save_revision().publish()
            Post.objects.get(pk=post.pk).unpublish()

        assert (outbound.rendered, outbound.sent) == ([], [])

    @pytest.mark.parametrize("change", ["restrict", "republish"])
    def test_page_changed_during_render_is_not_announced(
        self, blog, outbound, django_capture_on_commit_callbacks, change
    ):
        post = draft_post(blog)
        with django_capture_on_commit_callbacks() as callbacks:
            revision = post.save_revision()
            revision.publish()
        (deliver,) = deliveries(callbacks)

        render = Post.get_description

        def render_then_change(self, *args, **kwargs):
            html = render(self, *args, **kwargs)
            if change == "restrict":
                restrict(blog)
            else:
                Post.objects.get(pk=post.pk).save_revision().publish()
            return html

        with patch.object(Post, "get_description", render_then_change):
            deliver()

        assert outbound.rendered == [post.pk]
        assert outbound.sent == []

    def test_post_moved_during_render_is_not_announced(self, blog, outbound, django_capture_on_commit_callbacks):
        post = draft_post(blog)
        destination = blog.get_parent().add_child(instance=Blog(title="Other blog", slug="other-blog"))
        with django_capture_on_commit_callbacks() as callbacks:
            revision = post.save_revision()
            revision.publish()
        (deliver,) = deliveries(callbacks)
        render = Post.get_description

        def render_then_move(self, *args, **kwargs):
            html = render(self, *args, **kwargs)
            Post.objects.get(pk=post.pk).move(destination, pos="last-child")
            return html

        with patch.object(Post, "get_description", render_then_move):
            deliver()

        moved = Post.objects.get(pk=post.pk)
        assert moved.live_revision_id == revision.pk
        assert moved.get_full_url() == f"http://{HOST}/blogs/other-blog/linking-post/"
        assert outbound.rendered == [post.pk]
        assert outbound.sent == []

    def test_site_hostname_changed_during_render_is_not_announced(
        self, blog, outbound, django_capture_on_commit_callbacks
    ):
        post = draft_post(blog)
        with django_capture_on_commit_callbacks() as callbacks:
            revision = post.save_revision()
            revision.publish()
        (deliver,) = deliveries(callbacks)
        render = Post.get_description
        stale = Site.get_site_root_paths()

        def render_then_rename_host(self, *args, **kwargs):
            html = render(self, *args, **kwargs)
            # Another process renames the site. A queryset update sends no signal,
            # and a concurrent worker refills the shared cache from a snapshot
            # taken before the rename committed: it still names the old hostname.
            Site.objects.filter(hostname=HOST).update(hostname="renamed.test")
            cache.set(SITE_ROOT_PATHS_CACHE_KEY, stale, 3600, version=SITE_ROOT_PATHS_CACHE_VERSION)
            return html

        shared = caches["default"]
        delete = shared.delete

        def delete_then_refill(key, *args, **kwargs):
            # The concurrent worker refills the entry right after any clear.
            result = delete(key, *args, **kwargs)
            shared.set(SITE_ROOT_PATHS_CACHE_KEY, stale, 3600, version=SITE_ROOT_PATHS_CACHE_VERSION)
            return result

        with (
            patch.object(Post, "get_description", render_then_rename_host),
            patch.object(shared, "delete", delete_then_refill),
        ):
            deliver()

        assert outbound.rendered == [post.pk]
        assert outbound.sent == []
        # The recheck neither cleared nor refilled the shared cache.
        assert cache.get(SITE_ROOT_PATHS_CACHE_KEY, version=SITE_ROOT_PATHS_CACHE_VERSION) == stale
        Site.clear_site_root_paths_cache()
        renamed = Post.objects.get(pk=post.pk)
        assert renamed.live_revision_id == revision.pk
        assert renamed.get_full_url() == "http://renamed.test/blogs/blog/linking-post/"

    def test_uncached_site_root_paths_match_wagtail(self, blog):
        other_home = Page.get_first_root_node().add_child(instance=Page(title="Other", slug="other-home"))
        Site.objects.create(hostname="other.test", port=8000, root_page=other_home)
        Site.clear_site_root_paths_cache()

        assert _uncached_site_root_paths("default") == Site.get_site_root_paths()

    @pytest.mark.parametrize("change", ["unpublish", "republish"])
    def test_page_changed_while_the_delivery_loads_it_is_not_announced(
        self, blog, outbound, django_capture_on_commit_callbacks, change
    ):
        """The delivery reads the page twice (base row, specific row); the second read decides."""
        post = draft_post(blog)
        specific_queryset = Post.objects.using

        def changed_before_specific_is_loaded(database):
            if change == "unpublish":
                Page.objects.filter(pk=post.pk).update(live=False)
            else:
                Page.objects.filter(pk=post.pk).update(live_revision=newer)
            return specific_queryset(database)

        with django_capture_on_commit_callbacks() as callbacks:
            post.save_revision().publish()
        (deliver,) = deliveries(callbacks)
        newer = Post.objects.get(pk=post.pk).save_revision()

        with patch.object(Post.objects, "using", changed_before_specific_is_loaded):
            deliver()

        assert (outbound.rendered, outbound.sent) == ([], [])

    def test_only_the_revision_that_is_live_at_commit_is_announced(
        self, blog, outbound, django_capture_on_commit_callbacks
    ):
        post = draft_post(blog)

        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            post.save_revision().publish()
            Post.objects.get(pk=post.pk).save_revision().publish()

        assert len(deliveries(callbacks)) == 2
        assert len(outbound.sent) == 1


@pytest.mark.django_db(transaction=True)
class TestCommitBoundary:
    """These tests really commit and roll back; no test transaction wraps them."""

    def test_rolled_back_publication_sends_nothing(self, blog, outbound):
        post = draft_post(blog)

        with pytest.raises(RuntimeError, match="abort"):
            with transaction.atomic():
                post.save_revision().publish()
                assert Post.objects.get(pk=post.pk).live is True
                raise RuntimeError("abort")

        assert Post.objects.get(pk=post.pk).live is False
        assert (outbound.rendered, outbound.sent) == ([], [])

    def test_committed_publication_sends_once(self, blog, outbound):
        post = draft_post(blog)

        with transaction.atomic():
            with transaction.atomic():
                post.save_revision().publish()
            assert outbound.sent == []

        assert Post.objects.get(pk=post.pk).live is True
        assert outbound.rendered == [post.pk]
        assert len(outbound.sent) == 1

    def test_restricted_publication_sends_nothing_after_commit(self, blog, outbound):
        post = draft_post(blog)
        restrict(blog)

        with transaction.atomic():
            post.save_revision().publish()

        assert Post.objects.get(pk=post.pk).live is True
        assert (outbound.rendered, outbound.sent) == ([], [])

    def test_sender_failure_keeps_the_committed_publication(self, blog, outbound, caplog):
        post = draft_post(blog)
        outbound.error = RuntimeError("cannot reach https://external.test/article?token=SECRET-MARKER")

        with transaction.atomic():
            post.save_revision().publish()

        assert len(outbound.sent) == 1
        assert Post.objects.get(pk=post.pk).live is True
        messages = [record.getMessage() for record in caplog.records if record.name.startswith("homepage")]
        assert messages == [f"Webmention delivery failed for page {post.pk}: RuntimeError"]
        assert "SECRET-MARKER" not in caplog.text

    def test_delivery_logging_failure_does_not_interrupt_commit_callbacks(self, blog, outbound):
        class FailingHandler(logging.Handler):
            def emit(self, record):
                raise OSError("logging unavailable")

        post = draft_post(blog)
        outbound.error = RuntimeError("delivery unavailable")
        later_callback = Mock()
        logger = logging.getLogger("homepage.core.webmention_integration")

        with patch.object(logger, "handlers", [FailingHandler()]), transaction.atomic():
            post.save_revision().publish()
            transaction.on_commit(later_callback)

        assert Post.objects.get(pk=post.pk).live is True
        assert len(outbound.sent) == 1
        later_callback.assert_called_once_with()

    def test_publication_outside_a_transaction_survives_a_sender_failure(self, blog, outbound):
        post = draft_post(blog)
        outbound.error = RuntimeError("down")

        post.save_revision().publish()

        assert len(outbound.sent) == 1
        assert Post.objects.get(pk=post.pk).live is True


class PublishingDatabaseRouter:
    """Route Wagtail's publication queries to the synthetic secondary database."""

    def db_for_read(self, model, **hints):
        return "legacy"

    def db_for_write(self, model, **hints):
        return "legacy"


@pytest.mark.django_db(transaction=True, databases=["default", "legacy"])
def test_base_page_publication_schedules_delivery_on_writer(django_capture_on_commit_callbacks):
    with patch("homepage.core.webmention_integration._send_webmentions_for") as send:
        with transaction.atomic(using="legacy"):
            with override_settings(DATABASE_ROUTERS=[PublishingDatabaseRouter()]):
                post = draft_post(create_blog())
                revision = post.save_revision()
                revision.publish()

            # Exercise the receiver with a base Page and the default read routing.
            base_page = Page.objects.using("legacy").get(pk=post.pk)
            assert not Page.objects.using("default").filter(pk=post.pk).exists()
            with (
                django_capture_on_commit_callbacks(using="legacy") as writer_callbacks,
                django_capture_on_commit_callbacks(using="default") as default_callbacks,
            ):
                send_webmentions_on_publish(sender=Post, instance=base_page, revision=revision)

            assert len(deliveries(writer_callbacks)) == 1
            assert deliveries(writer_callbacks)[0].args == (post.pk, revision.pk, "legacy")
            assert not deliveries(default_callbacks)
            send.assert_not_called()


@pytest.mark.django_db(transaction=True, databases=["default", "legacy"])
def test_secondary_publication_rollback_discards_delivery():
    with override_settings(DATABASE_ROUTERS=[PublishingDatabaseRouter()]):
        # Treebeard locks the parent row, so routed tree writes need a transaction there.
        with transaction.atomic(using="legacy"):
            post = draft_post(create_blog())
        with patch("homepage.core.webmention_integration._queue_webmentions") as deliver:
            with transaction.atomic(using="legacy"):
                post.save_revision().publish()
                assert Post.objects.using("legacy").get(pk=post.pk).live
                transaction.set_rollback(True, using="legacy")

            deliver.assert_not_called()

    assert not Post.objects.using("legacy").get(pk=post.pk).live


@pytest.mark.django_db(transaction=True, databases=["default", "legacy"])
@pytest.mark.parametrize("restricted", [False, True], ids=["public", "restricted-before-commit"])
def test_secondary_delivery_reloads_the_publication_from_its_database(restricted):
    page_id = 12345
    default_post = create_blog().add_child(instance=Post(pk=page_id, title="Default", slug="default", live=True))
    with override_settings(DATABASE_ROUTERS=[PublishingDatabaseRouter()]), transaction.atomic(using="legacy"):
        secondary_blog = create_blog()
        secondary_post = secondary_blog.add_child(
            instance=Post(pk=page_id, title="Secondary", slug="secondary", live=False)
        )
    assert default_post.pk == secondary_post.pk == page_id

    # Only the publishing database decides: a restriction on the same page id
    # in the default database must not suppress the delivery.
    PageViewRestriction.objects.using("default").create(page=default_post, restriction_type=PageViewRestriction.LOGIN)

    with patch("homepage.core.webmention_integration._send_webmentions_for") as send:
        with transaction.atomic(using="legacy"):
            with override_settings(DATABASE_ROUTERS=[PublishingDatabaseRouter()]):
                secondary_post.save_revision().publish()
                if restricted:
                    # Restricted after scheduling but before the commit: delivery must re-check it.
                    PageViewRestriction.objects.using("legacy").create(
                        page=secondary_blog, restriction_type=PageViewRestriction.LOGIN
                    )
            send.assert_not_called()

    if restricted:
        send.assert_not_called()
        return
    send.assert_called_once()
    (delivered,) = send.call_args.args
    assert delivered._state.db == "legacy"
    assert delivered.title == "Secondary"
    assert delivered.live


@pytest.mark.django_db(transaction=True, databases=["default", "legacy"])
@pytest.mark.parametrize("rename", [False, True], ids=["stable-host", "changed-host"])
def test_secondary_delivery_resolves_the_source_on_the_publishing_database(outbound, monkeypatch, rename):
    create_blog()
    stale = Site.get_site_root_paths()
    publishing_host = "publishing.test"
    resolve = Post.get_full_url
    resolved_urls = []

    def record_source_url(self):
        url = resolve(self)
        resolved_urls.append(url)
        return url

    def render_then_maybe_rename(self, *args, **kwargs):
        if rename:
            Site.objects.using("legacy").filter(hostname=publishing_host).update(hostname="renamed.test")
        return '<p><a href="https://external.test/article">Article</a></p>'

    monkeypatch.setattr(Post, "get_full_url", record_source_url)
    monkeypatch.setattr(Post, "get_description", render_then_maybe_rename)
    with transaction.atomic(using="legacy"):
        with override_settings(DATABASE_ROUTERS=[PublishingDatabaseRouter()]):
            post = draft_post(create_blog())
            Site.objects.using("legacy").filter(hostname=HOST).update(hostname=publishing_host)
            post.save_revision().publish()
        # Simulate a shared cache populated by default-database traffic before delivery.
        cache.set(SITE_ROOT_PATHS_CACHE_KEY, stale, 3600, version=SITE_ROOT_PATHS_CACHE_VERSION)
        assert outbound.sent == []

    path = "/blogs/blog/linking-post/"
    source = f"http://{publishing_host}{path}"
    assert resolved_urls == [source, f"http://renamed.test{path}" if rename else source]
    if rename:
        assert outbound.sent == []
    else:
        ((source_url, _),) = outbound.sent
        assert source_url == source
    assert cache.get(SITE_ROOT_PATHS_CACHE_KEY, version=SITE_ROOT_PATHS_CACHE_VERSION) == stale
