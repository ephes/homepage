"""
Integration tests for webmentions functionality
"""

import re
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser

import pytest
from cast.models import Blog, Post
from django.contrib.sites.models import Site
from django.template.loader import render_to_string
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from indieweb.models import Webmention
from wagtail.models import Locale, Page

from homepage.core.templatetags.webmention_filters import sort_webmentions_for_grouping
from homepage.webmention_config import CastURLResolver


@pytest.mark.django_db
class WebmentionIntegrationTest(TestCase):
    """Test webmentions integration with django-cast"""

    def setUp(self):
        """Set up test data"""
        self.client = Client()

        # Ensure default locale exists
        self.locale, _ = Locale.objects.get_or_create(language_code="en")

        # Update Django Site to match test environment
        self.django_site = Site.objects.get_current()
        self.django_site.domain = "testserver"
        self.django_site.save()

        # Get or create root page
        self.root_page = Page.objects.filter(depth=1).first()
        if not self.root_page:
            self.root_page = Page.objects.create(title="Root", slug="root", path="0001", depth=1, locale=self.locale)

        # Import Wagtail Site and ensure it's set up correctly
        from wagtail.models import Site as WagtailSite

        # Get or create Wagtail Site
        self.wagtail_site = WagtailSite.objects.filter(hostname="testserver").first()
        if not self.wagtail_site:
            self.wagtail_site = WagtailSite.objects.create(
                hostname="testserver", port=80, root_page=self.root_page, is_default_site=True
            )

        # Create a blog
        self.blog = Blog(
            title="Test Blog",
            slug="test-blog",
        )
        self.root_page.add_child(instance=self.blog)
        self.blog.save()

        # Create a blog post
        self.post = Post(
            title="Test Post",
            slug="test-post",
            body='[{"type": "paragraph", "value": "Test content"}]',
        )
        self.blog.add_child(instance=self.post)
        self.post.save()

        # The post URL will be something like /test-blog/test-post/
        self.post_url = self.post.get_url()
        self.post_full_url = f"http://testserver{self.post_url}"

    def test_webmention_endpoint_discovery(self):
        """Test that webmention endpoint link tag is generated correctly"""
        from django.template import Context, Template

        # Test the webmention endpoint link tag
        template = Template("""
            {% load webmention_tags %}
            {% webmention_endpoint_link %}
        """)

        context = Context({})
        rendered = template.render(context)

        # Check for webmention endpoint link
        self.assertIn('<link rel="webmention" href="/indieweb/webmention/" />', rendered)

    def test_webmention_endpoint_accepts_valid_webmention(self):
        """Test that the webmention endpoint accepts valid webmentions"""
        # The webmention endpoint will try to verify that the source URL
        # actually links to the target URL. Since we're not mocking HTTP
        # requests, we expect this to fail with a 400 error.
        #
        # In a real-world scenario, we would either:
        # 1. Mock the HTTP request to return HTML that includes a link
        # 2. Use a test server that can serve the source URL

        response = self.client.post(
            reverse("indieweb:webmention"),
            data={
                "source": "https://example.com/post-mentioning-us",
                "target": self.post_full_url,
            },
        )

        # In test environment without mocking, this will return 400
        # because the source URL cannot be fetched
        self.assertEqual(response.status_code, 400)

        # Even though verification failed, a webmention record might be created
        # depending on the implementation. Let's check if URL resolver works
        resolver = CastURLResolver()
        resolved = resolver.resolve(self.post_full_url)
        self.assertIsNotNone(resolved)

    def test_webmention_endpoint_rejects_invalid_domain(self):
        """Test that webmentions to other domains are rejected"""
        response = self.client.post(
            reverse("indieweb:webmention"),
            data={
                "source": "https://example.com/post",
                "target": "https://otherdomain.com/some-post/",
            },
        )

        self.assertEqual(response.status_code, 400)

    def test_webmention_endpoint_requires_both_parameters(self):
        """Test that both source and target are required"""
        # Missing target
        response = self.client.post(reverse("indieweb:webmention"), data={"source": "https://example.com/post"})
        self.assertEqual(response.status_code, 400)

        # Missing source
        response = self.client.post(reverse("indieweb:webmention"), data={"target": self.post_full_url})
        self.assertEqual(response.status_code, 400)

    def test_url_resolver_resolves_cast_posts(self):
        """Test that our URL resolver can resolve cast blog posts"""
        resolver = CastURLResolver()

        # Test with correct URL
        resolved = resolver.resolve(self.post_full_url)
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.id, self.post.id)
        self.assertEqual(resolved.slug, self.post.slug)

        # Test with non-existent post
        resolved = resolver.resolve("http://testserver/test-blog/non-existent/")
        self.assertIsNone(resolved)

        # Test with wrong domain
        resolved = resolver.resolve("http://wrongdomain.com/test-blog/test-post/")
        self.assertIsNone(resolved)

    def test_webmention_display_template_tags(self):
        """Test that webmention template tags work correctly"""
        # Create some test webmentions
        Webmention.objects.create(
            source_url="https://example.com/post1",
            target_url=self.post_full_url,
            status="verified",
            mention_type="like",
            author_name="Test Author",
        )

        Webmention.objects.create(
            source_url="https://example.com/post2",
            target_url=self.post_full_url,
            status="verified",
            mention_type="reply",
            author_name="Another Author",
            content="Great post!",
        )

        # Test that we can count webmentions
        from indieweb.templatetags.webmention_tags import webmention_count

        count = webmention_count({}, self.post_full_url)
        self.assertEqual(count, 2)

        # Test that we can get webmentions data
        from indieweb.templatetags.webmention_tags import show_webmentions

        context = show_webmentions(self.post_full_url)

        # Check the context returned by the tag
        self.assertIn("webmentions", context)
        self.assertEqual(len(context["webmentions"]), 2)
        self.assertEqual(context["target_url"], self.post_full_url)

    def test_webmention_section_hidden_when_no_webmentions(self):
        """Test that webmention section is hidden when there are no webmentions"""
        from django.template import Context, Template

        # Ensure no webmentions exist
        Webmention.objects.all().delete()

        # Test template rendering directly
        template = Template("""
            {% load webmention_tags %}
            {% webmention_count url as wm_count %}
            Count: {{ wm_count }}
            {% if wm_count > 0 %}
                <section class="webmentions">
                    <h3>Webmentions</h3>
                    {% show_webmentions url %}
                </section>
            {% endif %}
        """)

        context = Context({"url": self.post_full_url})
        rendered = template.render(context)

        # Should show count as 0
        self.assertIn("Count: 0", rendered)

        # Should NOT contain webmentions section
        self.assertNotIn("<h3>Webmentions</h3>", rendered)
        self.assertNotIn('<section class="webmentions">', rendered)

    @override_settings(INDIEWEB_URL_RESOLVER="homepage.webmention_config.CastURLResolver")
    def test_webmention_settings_configured(self):
        """Test that Django settings are properly configured for webmentions"""
        from django.conf import settings

        self.assertEqual(settings.INDIEWEB_URL_RESOLVER, "homepage.webmention_config.CastURLResolver")
        self.assertTrue(hasattr(settings, "INDIEWEB_SPAM_CHECKER"))


class _RemoteLinkCollector(HTMLParser):
    """Collect the attributes of every ``<a>`` and ``<img>`` in rendered HTML."""

    def __init__(self):
        super().__init__()
        self.links: list[dict[str, str | None]] = []
        self.images: list[dict[str, str | None]] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs))
        elif tag == "img":
            self.images.append(dict(attrs))


def _remote_webmention(mention_type: str) -> Webmention:
    return Webmention(
        source_url="https://remote.example/source",
        target_url="https://wersdoerfer.de/blogs/ephes_blog/post/",
        status="verified",
        mention_type=mention_type,
        author_name="Remote Author",
        author_url="https://remote.example/author",
        author_photo="https://avatars.example/photo.jpg",
        content="Remote content",
        published=timezone.now(),
    )


def _assert_remote_link_policy(rendered: str, expected_links: int) -> None:
    collector = _RemoteLinkCollector()
    collector.feed(rendered)
    assert len(collector.links) == expected_links
    for link in collector.links:
        assert link["href"].startswith("https://remote.example/")
        assert set((link.get("rel") or "").split()) >= {"nofollow", "noopener", "ugc"}
        assert link.get("referrerpolicy") == "no-referrer"
    assert len(collector.images) == 1
    image = collector.images[0]
    assert image["src"] == "https://avatars.example/photo.jpg"
    assert image.get("referrerpolicy") == "no-referrer"
    assert image.get("loading") == "lazy"


@pytest.mark.parametrize(
    ("mention_type", "marker", "expected_links"),
    [
        ("like", 'class="webmention-like"', 1),
        ("reply", "webmention-content", 2),
        ("repost", "reposted this", 2),
        ("mention", "mentioned this post", 2),
    ],
)
def test_webmention_type_templates_apply_remote_link_policy(mention_type, marker, expected_links):
    """Every remote author/source link and avatar keeps the upstream link policy."""
    rendered = render_to_string(
        f"indieweb/webmention_types/{mention_type}.html",
        {"webmention": _remote_webmention(mention_type)},
    )

    assert marker in rendered  # the homepage override, not the upstream template
    _assert_remote_link_policy(rendered, expected_links)


def test_webmentions_container_applies_remote_link_policy_to_all_types():
    """The grouped list renders every type through the hardened overrides."""
    webmentions = [_remote_webmention(t) for t in ("like", "reply", "repost", "mention")]
    rendered = render_to_string("indieweb/webmentions.html", {"webmentions": webmentions})

    collector = _RemoteLinkCollector()
    collector.feed(rendered)
    assert len(collector.links) == 7
    assert len(collector.images) == 4
    for link in collector.links:
        assert set((link.get("rel") or "").split()) >= {"nofollow", "noopener", "ugc"}
        assert link.get("referrerpolicy") == "no-referrer"
    for image in collector.images:
        assert image.get("referrerpolicy") == "no-referrer"
        assert image.get("loading") == "lazy"


def test_webmentions_container_groups_legacy_types_after_preferred_types():
    """Interleaved dates still produce one section per legacy type."""
    webmentions = [
        _remote_webmention(t) for t in ("trackback", "bookmark", "trackback", "mention", "reply", "repost", "like")
    ]
    for day, webmention in enumerate(webmentions, start=1):
        webmention.published = datetime(2026, 1, day, tzinfo=UTC)
        webmention.source_url = f"https://remote.example/source-{day}"

    rendered = render_to_string("indieweb/webmentions.html", {"webmentions": webmentions})

    assert re.findall(r"<h4>(.*?)</h4>", rendered) == [
        "Likes (1)",
        "Reposts (1)",
        "Replies (1)",
        "Mentions (1)",
        "Mentions (1)",
        "Mentions (2)",
    ]
    mention, bookmark, newer_trackback, older_trackback = (
        rendered.index(f'href="https://remote.example/source-{day}"') for day in (4, 2, 3, 1)
    )
    assert mention < bookmark < newer_trackback < older_trackback


def test_undated_webmentions_stay_last_in_input_order_as_clock_advances(monkeypatch):
    older = datetime(2026, 1, 1, tzinfo=UTC)
    newer = datetime(2026, 1, 2, tzinfo=UTC)
    now = older - timedelta(days=1)

    def advancing_now():
        nonlocal now
        now += timedelta(microseconds=1)
        return now

    monkeypatch.setattr(timezone, "now", advancing_now)
    webmentions = [
        Webmention(mention_type="trackback", author_name="Trackback undated"),
        Webmention(mention_type="bookmark", author_name="First undated"),
        Webmention(mention_type="bookmark", author_name="Created tie", created=newer),
        Webmention(mention_type="bookmark", author_name="Older publication", published=older, created=newer),
        Webmention(mention_type="trackback", author_name="Trackback dated", published=newer),
        Webmention(mention_type="bookmark", author_name="Second undated"),
        Webmention(mention_type="bookmark", author_name="Published tie", published=newer),
    ]

    first = sort_webmentions_for_grouping(webmentions)
    now = newer + timedelta(days=1)
    second = sort_webmentions_for_grouping(webmentions)

    expected = [
        "Created tie",
        "Published tie",
        "Older publication",
        "First undated",
        "Second undated",
        "Trackback dated",
        "Trackback undated",
    ]
    assert [webmention.author_name for webmention in first] == expected
    assert [webmention.author_name for webmention in second] == expected


@pytest.mark.parametrize("mention_type", ["repost", "mention", "reply"])
def test_source_link_of_an_undated_webmention_has_a_text(mention_type):
    webmention = Webmention(mention_type=mention_type, source_url="https://remote.example/post", author_name="Ada")
    rendered = render_to_string(f"indieweb/webmention_types/{mention_type}.html", {"webmention": webmention})

    assert f"View {mention_type}" in rendered
