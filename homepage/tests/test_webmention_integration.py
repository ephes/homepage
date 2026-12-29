"""
Tests for webmention sending integration with django-cast.
"""

from unittest.mock import Mock, patch

from django.test import TestCase

from homepage.core import webmention_integration


@patch.object(webmention_integration, "_committed_public_post")
class TestWebmentionIntegration(TestCase):
    def test_webmention_sending_uses_body_html_method(self, committed_post):
        """Test that webmention sending uses get_description with render_detail=True."""

        # Create a mock Post class
        class MockPostClass(type):
            pass

        # Create mock post instance
        mock_post = Mock()
        mock_post._state.db = "default"
        mock_post.__class__ = MockPostClass
        mock_post.get_full_url.return_value = "https://example.com/post/1/"
        committed_post.return_value = mock_post

        # Mock the get_description method
        mock_post.get_description = Mock(
            return_value='<p>Test content with <a href="https://external.com">link</a></p>'
        )

        # Create mock page with specific attribute returning our mock post
        mock_page = Mock()
        mock_page.specific = mock_post

        # Mock the imports and WebmentionSender
        with patch.object(webmention_integration, "Post", MockPostClass):
            with patch.object(webmention_integration, "Episode", Mock):
                with patch.object(webmention_integration, "WebmentionSender") as MockSender:
                    # Mock webmention sender
                    mock_sender = Mock()
                    mock_sender.extract_urls.return_value = []
                    mock_sender.select_target_urls.return_value = []
                    mock_sender.send_webmentions.return_value = [{"target": "https://external.com", "success": True}]
                    MockSender.return_value = mock_sender

                    # Send for the published post directly
                    webmention_integration._send_webmentions_for(mock_page.specific)

                    # Verify that get_description was called with correct parameters
                    mock_post.get_description.assert_called_once()
                    call_kwargs = mock_post.get_description.call_args.kwargs
                    assert call_kwargs["render_detail"] is True
                    assert call_kwargs["escape_html"] is False
                    assert call_kwargs["remove_newlines"] is False

                    # Verify webmentions were sent with correct parameters
                    mock_sender.send_webmentions.assert_called_once_with(
                        source_url="https://example.com/post/1/",
                        html_content='<p>Test content with <a href="https://external.com">link</a></p>',
                    )

    def test_webmention_sending_logs_results(self, committed_post):
        """Test that webmention sending logs success and failure results."""

        # Create a mock Post class
        class MockPostClass(type):
            pass

        # Create mock post instance
        mock_post = Mock()
        mock_post._state.db = "default"
        mock_post.__class__ = MockPostClass
        mock_post.get_full_url.return_value = "https://example.com/post/1/"
        mock_post.pk = 17
        committed_post.return_value = mock_post

        # Mock the get_description method
        mock_post.get_description = Mock(
            return_value='<p>Links: <a href="https://success.com">1</a> <a href="https://fail.com">2</a></p>'
        )

        # Create mock page
        mock_page = Mock()
        mock_page.specific = mock_post

        # Mock the imports and WebmentionSender
        with patch.object(webmention_integration, "Post", MockPostClass):
            with patch.object(webmention_integration, "Episode", Mock):
                with patch.object(webmention_integration, "WebmentionSender") as MockSender:
                    # Mock webmention sender with mixed results
                    mock_sender = Mock()
                    mock_sender.extract_urls.return_value = []
                    mock_sender.select_target_urls.return_value = []
                    mock_sender.send_webmentions.return_value = [
                        {"target": "https://success.com", "success": True},
                        {"target": "https://fail.com", "success": False, "error": "Connection refused"},
                    ]
                    MockSender.return_value = mock_sender

                    # Capture print output
                    with patch("builtins.print") as mock_print:
                        # Send for the published post directly
                        webmention_integration._send_webmentions_for(mock_page.specific)

                        # Verify logging output
                        mock_print.assert_any_call("Webmentions sent for page 17: 1 successful, 1 failed")
                        mock_print.assert_any_call("  ✓ Sent webmention to https://success.com")
                        mock_print.assert_any_call("  ✗ Failed to send to https://fail.com (error)")
