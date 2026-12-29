"""
Simple tests for micropub endpoints that don't require full Wagtail setup.
"""

from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase

from .converters import ContentConverter
from .forms import MicropubPostForm

User = get_user_model()

BLOGS = [SimpleNamespace(slug="alpha", title="Alpha")]


class MicropubFormTests(TestCase):
    """Tests for the MicropubPostForm."""

    def test_form_valid_note(self):
        """Test form validation for a note."""
        form_data = {"blog": "alpha", "post_type": "note", "content": "This is a test note.", "category": "test, note"}

        form = MicropubPostForm(data=form_data, blogs=BLOGS)
        self.assertTrue(form.is_valid())

    def test_form_valid_article(self):
        """Test form validation for an article."""
        form_data = {
            "blog": "alpha",
            "post_type": "article",
            "name": "Test Article",
            "content": "This is the article content.",
        }

        form = MicropubPostForm(data=form_data, blogs=BLOGS)
        self.assertTrue(form.is_valid())

    def test_form_requires_content(self):
        """Test that content is required."""
        form_data = {"blog": "alpha", "post_type": "note", "content": ""}

        form = MicropubPostForm(data=form_data, blogs=BLOGS)
        self.assertFalse(form.is_valid())
        self.assertIn("content", form.errors)

    def test_to_micropub_properties(self):
        """Test conversion to micropub properties."""
        form_data = {
            "blog": "alpha",
            "post_type": "article",
            "name": "Test Article",
            "content": "Article content",
            "category": "python, django",
            "photo": "https://example.com/photo.jpg",
        }

        form = MicropubPostForm(data=form_data, blogs=BLOGS)
        self.assertTrue(form.is_valid())

        properties = form.to_micropub_properties()

        self.assertEqual(properties["name"], ["Test Article"])
        self.assertEqual(properties["content"], ["Article content"])
        self.assertEqual(properties["category"], ["python", "django"])
        self.assertEqual(properties["photo"], ["https://example.com/photo.jpg"])
        self.assertEqual(properties["mp-channel"], ["alpha"])

    def test_category_cleaning(self):
        """Test that categories are properly cleaned and split."""
        form_data = {
            "blog": "alpha",
            "post_type": "note",
            "content": "Test content",
            "category": " python ,  django  , testing ",
        }

        form = MicropubPostForm(data=form_data, blogs=BLOGS)
        self.assertTrue(form.is_valid())

        # Check cleaned categories
        self.assertEqual(form.cleaned_data["category"], ["python", "django", "testing"])


class ContentConverterTests(TestCase):
    """Tests for the ContentConverter."""

    def setUp(self):
        """Set up test data."""
        self.converter = ContentConverter()

    def test_convert_plain_text(self):
        """Test converting plain text to blocks."""
        content = "This is a simple paragraph."
        blocks = self.converter.convert_content(content, {})

        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0][0], "paragraph")
        self.assertIn("This is a simple paragraph", blocks[0][1])

    def test_convert_with_heading(self):
        """Test converting text with markdown-style heading."""
        content = "# This is a heading\n\nThis is a paragraph."
        blocks = self.converter.convert_content(content, {})

        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0][0], "paragraph")
        self.assertEqual(blocks[0][1], "<h2>This is a heading</h2>")
        self.assertEqual(blocks[1][0], "paragraph")

    def test_convert_markdown_heading_levels(self):
        """Test markdown headings become rich text paragraphs preserving levels."""
        content = "## Foo\n\n### Bar\n\n#### Baz"
        blocks = self.converter.convert_content(content, {})

        self.assertEqual(
            blocks,
            [
                ("paragraph", "<h2>Foo</h2>"),
                ("paragraph", "<h3>Bar</h3>"),
                ("paragraph", "<h4>Baz</h4>"),
            ],
        )

    def test_convert_markdown_heading_escapes_html(self):
        """Test markdown heading text is HTML escaped."""
        content = "### <script>alert('x')</script>"
        blocks = self.converter.convert_content(content, {})

        self.assertEqual(blocks[0][0], "paragraph")
        self.assertEqual(blocks[0][1], "<h3>&lt;script&gt;alert('x')&lt;/script&gt;</h3>")

    def test_convert_html_heading_preserves_level(self):
        """Test HTML headings become rich text paragraphs preserving tags."""
        content = "<h3>HTML Heading</h3>"
        blocks = self.converter.convert_content(content, {})

        self.assertEqual(blocks, [("paragraph", "<h3>HTML Heading</h3>")])

    def test_convert_code_block(self):
        """Test converting code blocks."""
        content = """Here's some code:

```python
def hello():
    print("Hello, World!")
```

More text after."""

        blocks = self.converter.convert_content(content, {})

        # Should have paragraph, code, paragraph
        self.assertEqual(len(blocks), 3)
        self.assertEqual(blocks[0][0], "paragraph")
        self.assertEqual(blocks[1][0], "code")
        self.assertEqual(blocks[1][1]["language"], "python")
        self.assertIn('print("Hello, World!")', blocks[1][1]["source"])
        self.assertEqual(blocks[2][0], "paragraph")

    def test_browser_line_endings_convert_like_unix_ones(self):
        """Browsers submit textarea content with CRLF line endings."""
        content = "# Heading\n\nFirst line\nsecond line\n\n```python\nx = 1\n\ny = 2\n```\n\nLast paragraph"
        expected = [
            ("paragraph", "<h2>Heading</h2>"),
            ("paragraph", "<p>First line<br/>second line</p>"),
            ("code", {"language": "python", "source": "x = 1\n\ny = 2"}),
            ("paragraph", "<p>Last paragraph</p>"),
        ]

        for newline in ("\n", "\r\n", "\r"):
            with self.subTest(newline=newline):
                submitted = content.replace("\n", newline)
                self.assertEqual(self.converter.convert_content(submitted, {"content": [submitted]}), expected)

    def test_convert_html_content(self):
        """Test converting HTML content."""
        # The converter expects HTML content to be passed directly
        content = "<p>This is <strong>HTML</strong> content.</p>"

        blocks = self.converter.convert_content(content, {})

        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0][0], "paragraph")
        self.assertIn("<strong>HTML</strong>", blocks[0][1])

    def test_handle_photo_property(self):
        """Test handling photo property."""
        content = "Check out this photo!"
        properties = {"photo": ["https://example.com/photo.jpg"]}

        blocks = self.converter.convert_content(content, properties)

        # Should have paragraph and photo
        self.assertTrue(any("<img" in str(block[1]) for block in blocks))
        self.assertTrue(any("example.com/photo.jpg" in str(block[1]) for block in blocks))

    def test_plain_text_of_html(self):
        """Markup goes, and words of neighbouring blocks stay apart."""
        html = "<h1>Hello</h1><p>a <b>bo</b>ld &amp; <i>new</i><br>day</p><script>alert(1)</script><ul><li>x</li></ul>"

        for properties in ({"content": [{"html": html}]}, {"content": [html]}):
            self.assertEqual(self.converter.plain_text(html, properties), "Hello a bold & new day x")

    def test_plain_text_keeps_literal_text(self):
        """What is stored literally is no markup."""
        self.assertEqual(
            self.converter.plain_text("a < b <em>c</em>", {"content": ["a < b <em>c</em>"]}), "a < b <em>c</em>"
        )
        self.assertEqual(self.converter.plain_text("<p>x</p>", {"content": [{"text": "<p>x</p>"}]}), "<p>x</p>")
