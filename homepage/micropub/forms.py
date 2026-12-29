"""
Forms for local micropub posting.
"""

from uuid import uuid4

from crispy_bootstrap5.bootstrap5 import FloatingField
from crispy_forms.helper import FormHelper
from crispy_forms.layout import HTML, Div, Field, Layout, Submit
from django import forms

from .validation import MAX_CATEGORY_COUNT, MAX_CATEGORY_TEXT_LENGTH, TITLE_FIELD, validate_category, validate_title


class MicropubPostForm(forms.Form):
    """Form for creating micropub posts locally."""

    POST_TYPE_CHOICES = [
        ("note", "Note (no title)"),
        ("article", "Article (with title)"),
    ]

    # Sent again with the same input, for example because the answer got lost, it makes no second post.
    submission = forms.UUIDField(required=False, initial=uuid4, widget=forms.HiddenInput)

    blog = forms.ChoiceField(
        label="Blog",
        help_text="Only blogs you may add and publish posts in are listed",
    )

    post_type = forms.ChoiceField(
        choices=POST_TYPE_CHOICES, initial="note", widget=forms.RadioSelect, label="Post Type"
    )

    name = forms.CharField(
        required=False,
        label="Title",
        max_length=TITLE_FIELD.max_length,
        validators=[validate_title],
        help_text="Leave empty for a note",
        widget=forms.TextInput(attrs={"placeholder": "Post Title"}),
    )

    content = forms.CharField(
        widget=forms.Textarea(
            attrs={
                "rows": 10,
                "placeholder": "Write your content here...\n\nSupports HTML and Markdown-style code blocks.",
            }
        ),
        label="Content",
        help_text="Plain text is stored literally. For HTML, start with a block tag such as &lt;p&gt;.",
    )

    category = forms.CharField(
        required=False,
        strip=False,
        label="Tags/Categories",
        help_text=(
            f"Comma-separated list of up to {MAX_CATEGORY_COUNT} entries and {MAX_CATEGORY_TEXT_LENGTH} characters"
        ),
        widget=forms.TextInput(attrs={"placeholder": "indieweb, micropub, django"}),
    )

    published = forms.DateTimeField(
        required=False,
        label="Published Date",
        help_text="Time in UTC. Leave empty for the current time",
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )

    photo = forms.URLField(
        required=False,
        label="Photo URL",
        help_text="Optional photo to include",
        widget=forms.URLInput(attrs={"placeholder": "https://example.com/photo.jpg"}),
    )

    def __init__(self, *args, blogs=(), default_blog_slug=None, **kwargs):
        """``blogs`` are the blogs the current user may publish into (see ``publishable_blogs_for_user``)."""
        super().__init__(*args, **kwargs)
        self.fields["blog"].choices = [(blog.slug, blog.title) for blog in blogs]
        slugs = [blog.slug for blog in blogs]
        if default_blog_slug in slugs:
            self.fields["blog"].initial = default_blog_slug
        elif len(slugs) == 1:
            self.fields["blog"].initial = slugs[0]
        self.helper = FormHelper()
        self.helper.form_method = "post"
        self.helper.form_class = "micropub-form"
        self.helper.layout = Layout(
            "submission",
            Div(HTML("<h3>Create a Post</h3>"), Field("blog"), Field("post_type"), css_class="mb-3"),
            Div(FloatingField("name"), css_id="title-field", css_class="mb-3"),
            FloatingField("content"),
            Div(FloatingField("category"), FloatingField("photo"), FloatingField("published"), css_class="mb-3"),
            Submit("submit", "Publish", css_class="btn btn-primary"),
        )

    def clean_category(self):
        """Check the raw input budget before splitting and validating names."""
        categories = self.cleaned_data["category"]
        if len(categories) > MAX_CATEGORY_TEXT_LENGTH:
            raise forms.ValidationError(f"Categories must fit in {MAX_CATEGORY_TEXT_LENGTH} characters")
        if categories.count(",") >= MAX_CATEGORY_COUNT:
            raise forms.ValidationError(f"Enter at most {MAX_CATEGORY_COUNT} comma-separated categories")
        values = [name for name in map(str.strip, categories.split(",")) if name]
        for value in values:
            validate_category(value)
        return values

    def to_micropub_properties(self):
        """Convert form data to micropub properties."""
        properties = {}

        # Explicit target blog (Micropub channels extension); the handler re-checks
        # page permissions for it.
        properties["mp-channel"] = [self.cleaned_data["blog"]]

        # Add content
        content = self.cleaned_data.get("content", "")
        if content:
            properties["content"] = [content]

        # Add name if article
        if self.cleaned_data.get("post_type") == "article":
            name = self.cleaned_data.get("name", "")
            if name:
                properties["name"] = [name]

        # Add categories
        categories = self.cleaned_data.get("category", [])
        if categories:
            properties["category"] = categories

        # Add published date
        published = self.cleaned_data.get("published")
        if published:
            properties["published"] = [published.isoformat()]

        # Add photo
        photo = self.cleaned_data.get("photo", "")
        if photo:
            properties["photo"] = [photo]

        return properties
