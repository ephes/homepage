# Micropub Integration for Django-Cast

This Django app provides a Micropub handler for creating blog posts in django-cast via the IndieWeb Micropub protocol.

## Features

- **Micropub Handler**: Converts Micropub requests to django-cast Post objects
- **Content Conversion**: Handles various content types (HTML, plain text, markdown-style code blocks)
- **StreamField Integration**: Creates proper Wagtail StreamField blocks
- **Local Form Interface**: Web form for testing Micropub posting without external clients
- **Management Command**: Create posts from the command line

## URL Structure

The app integrates with both django-indieweb and provides its own local interface:

- `/indieweb/micropub/` - The Micropub API endpoint (provided by django-indieweb)
- `/indieweb/micropub-form/` - Local form interface for creating posts
- `/indieweb/micropub-form/preview/` - Preview endpoint for content conversion (POST)

## Configuration

Add to your Django settings:

```python
# Micropub handler configuration
INDIEWEB_MICROPUB_HANDLER = "homepage.micropub.handler.CastPostMicropubHandler"

# Your site URL (for local development)
INDIEWEB_ME_URL = env("INDIEWEB_ME_URL", default="http://localhost:8000")

# Blog (slug) used when a client does not select one via mp-channel
MICROPUB_DEFAULT_BLOG_SLUG = env("MICROPUB_DEFAULT_BLOG_SLUG", default="ephes_blog")
```

## Target Blog and Permissions

Every post goes into an explicitly determined blog:

- Clients select a blog with the `mp-channel` property (Micropub channels
  extension), using a blog slug. `GET /indieweb/micropub/?q=channel` (and
  `q=config`) lists the blogs the token owner may publish into.
- Without `mp-channel`, the blog named by `MICROPUB_DEFAULT_BLOG_SLUG` is used.
  There is no fallback to some other blog: an unknown, non-live or ambiguous
  slug rejects the request.
- The local form shows a blog selector limited to the same publishable blogs.

The posting user (the token owner for IndieAuth requests) needs the Wagtail
page permissions to **add and publish** pages below the target blog
(`can_add_subpage` and `can_publish_subpage`, granted via group page
permissions in the Wagtail admin, or as a superuser). Inactive users never
qualify. Rejected requests create nothing; the Micropub endpoint answers them
with `400 invalid_request` (django-indieweb maps handler `ValueError`s to that
response), and the form shows a generic error message.

After waiting for the target blog's row lock, creation rechecks the selected
identity, live status and slug ambiguity, then applies Wagtail's add/publish
policy with a freshly loaded user. Changes committed during the wait reject
creation without a partial page or revision. Permission/group rows themselves
are not held locked throughout publication. Channel discovery reuses Wagtail's
per-user permission cache; the one-versus-fifty-blog query oracle protects
bounded SQL and preserves denied branches and ambiguous-slug exclusion.

`q=source` lookups resolve the URL through the Wagtail page tree and require
Wagtail **edit** permission on the post (not mere ownership).
A post or content type that disappears after the route lookup receives the
ordinary missing-target response (`400 invalid_request`).

Only creating posts and `q=source` lookups are supported. The Micropub
`update`, `delete` and `undelete` actions are rejected with
`400 invalid_request` and change nothing (the handler raises `ValueError`, so
clients do not report a success that did not happen). Edit or unpublish posts
in the Wagtail admin instead.

Replies, likes, reposts and bookmarks (`in-reply-to`, `like-of`, `repost-of`,
`bookmark-of`) are refused with `400 invalid_request`: a post has no place for the
link, so it would appear without what it refers to.

## Drafts and Private Posts

- `post-status: draft` saves an unpublished Wagtail draft (one revision, no
  `page_published`, no webmentions). Publish it in the Wagtail admin.
- `visibility` other than `public` and `post-status` other than `published` or
  `draft` are refused with `400` and a JSON `error_description` before anything
  is stored, uploaded photos included. The handler names what it supports in
  `supported_post_statuses` and `supported_visibilities`; django-indieweb checks
  requests against them.

## Usage

### Via Micropub Clients

Use any Micropub client (like Quill, Indigenous, etc.) with:
- Endpoint: `https://yoursite.com/indieweb/micropub/`
- Authentication: IndieAuth

### Via Local Form

1. Navigate to `/indieweb/micropub-form/`
2. Choose post type (note or article)
3. Fill in content and optional fields
4. Click "Publish"

Switching to Note hides the article title and excludes it from submission.
Switching back to Article before publishing restores the title you typed.

The browser tab keeps the input (`sessionStorage`) until a post was created from it.
If the login has expired when you publish, the login page opens; after the login the
form shows the input again.

Every form has an ID (`submission`), which the browser keeps with the input. If the answer
to a published post gets lost and the same author sends the same input with it again, the
handler returns the first post instead of publishing a second one: `translation_key` of the
page is derived from the ID, the author and the input, and Wagtail keeps it unique. Changed
input makes a post of its own; the form says so. External Micropub clients send no such ID.

After creating a post, the form redirects back and shows a confirmation with a
link to the post. The confirmation still appears if writing the success log fails.

### Via Management Command

```bash
python manage.py test_micropub --title "My Post" --content "Post content" [--blog ephes_blog] [--publish]
```

The command publishes a real post (and sends its webmentions). Outside of
`DEBUG` it refuses unless `--publish` is given; refusals and failures exit with
status 1.

## Handler Details

The `CastPostMicropubHandler` class:
- Creates posts in the blog selected via `mp-channel`, or `MICROPUB_DEFAULT_BLOG_SLUG`
- Enforces Wagtail add + publish page permissions on the target blog
- Converts micropub properties to Post model fields
- Takes the first 50 characters of the content as the title if there is none, of HTML only the text
- Applies categories/tags before saving the post's single revision; a category
  that is not text rejects the request
- Publishes that revision immediately, unless it is a draft, through Wagtail's revision API
  (`revision.publish()`), so the live revision holds the tags and the
  `page_published` signal (webmentions, django-cast media preparation) fires
  once, exactly as for a post published in the Wagtail admin
- Runs in one transaction: a failure while tagging or publishing creates nothing
- Never logs property values (content, titles, categories, photo URLs); it logs
  property names, counts, ids and exception class names only
- Rejects `update`, `delete` and `undelete` with `ValueError` (not supported)

## Content Conversion

Supports:
- HTML content with allowed tags
- Plain text with automatic paragraph breaks (LF, CRLF and CR line endings)
- Markdown-style code blocks (```language); the language may be any word without backticks, such as `c++`.
  A code block without a language, also in HTML, is stored as `text`, because the CMS requires one
- Headings (# syntax in plain text)
- Uploaded photos (`photos.py`): a photo stored by the media endpoint or sent
  with the post becomes a Wagtail image with its own copy of the file and an
  `image` block, so the CMS keeps it when the post is saved. This also covers an
  uploaded `<img>` directly in a paragraph of HTML content. Title: the post's
  title; description: the alternative text (at most 255 characters). A damaged
  or missing upload is rejected with `400`; a rejected post leaves no image
- Other photo URLs and uploaded GIFs (converted to image HTML, not downloaded;
  the CMS editor shows the picture as the character 🖼 and saving keeps it, see
  `rich_text.py`)
- For both, the alternative text from
  `mp-photo-alt` (a list of strings aligned with `photo`) at the same position,
  or from a `{"value", "alt"}` object; no entry at a photo's position gives an
  empty `alt`, or for an image block the title of the image, which is the title
  of the post. Other photo shapes are rejected with `400`, and so is an
  `mp-photo-alt` that is not a list of strings after django-indieweb's
  normalization: inside a JSON `properties` envelope it must be an array (a
  `null` element is refused); flat JSON and forms may send a single string,
  which becomes a one-element list
- Location data (formatted with OpenStreetMap links)

All paragraph HTML (from HTML input, plain text, photos and locations) is
sanitized with `nh3`, a runtime dependency, against the converter's tag
allow-list before it is stored; scripts, event handlers and `javascript:` URLs
are removed. There is no unsanitized fallback. Line breaks and
rules are stored as `<br/>` and `<hr/>`, because Wagtail's editor cannot open a
stored `<br>` or `<hr>`. Paragraphs inside a
blockquote or list item, as Markdown renderers write them, are replaced by their
text with an empty line between them: Wagtail's editor would move them out of the
quote or list. For the same reason a list item outside a list is put into one, and
a quote is split around lists, headings, rules and quotes inside it, so the text
after them stays quoted. django-cast's `fit_editor_structure` does this, also for
Markdown sent to the editor API.

The preview page (`/indieweb/micropub-form/preview/`) requires a logged-in
session and a valid CSRF token on the POST request. For logged-in clients,
unsupported methods that pass middleware checks return `405 Method Not Allowed`
with `Allow: POST` before content conversion. The preview escapes code blocks and
sanitizes paragraph HTML against the converter's tag allow-list before
rendering; form messages are rendered with autoescaping.

HTML conversion preserves the order of top-level text and allowed inline tags
(links, emphasis and line breaks), grouping adjacent inline content into
paragraphs. Paragraphs, lists, headings, blockquotes, preformatted code and
horizontal rules separate those groups. Disallowed markup is sanitized first.
Text entities remain text, including escaped tag-looking literals.

JSON `content: [{"text": "..."}]` explicitly selects plain text: angle brackets
and ampersands are escaped before generated paragraph/line-break markup is
added. `content: [{"html": "..."}]` explicitly selects sanitized HTML, including
inline-only HTML. If both keys are present, `html` takes precedence.

Bare strings (form-encoded requests and the local form) are treated as HTML only
when they contain a block-level marker: `<p>`, `<br`, `<div`, `<h`, `<ul`,
`<ol`, `<blockquote` or `<pre`. Any other bare string is plain text and is
stored literally, so `see <a href="...">this</a>` or `<em>word</em>` without
such a marker shows the tags as text instead of a link or emphasis. Wrap the
content in `<p>...</p>` (or send JSON `html`) for inline markup, and use the
JSON `text` form for literal text that contains one of the markers. Plain text
still supports fenced code and Markdown-style headings.

Fenced code keeps its exact source whitespace: indentation, tabs, trailing spaces
and blank first/last code lines survive publication, preview and `q=source`.
Only the fences and their delimiter newlines are removed, matching HTML code
imports. Surrounding prose still follows the paragraph conversion above.

Locations accept a plain text label, a dictionary with `latitude`/`longitude`
and optional `name`, an h-geo object with those values in property arrays, or a
`geo:` URI. Coordinates must be finite decimal numbers or numeric strings in
the inclusive latitude range -90–90 and longitude range -180–180, written in
at most 32 characters with a decimal exponent between -32 and 32. Zero is valid.
Generated map links and default labels use fixed-point decimals (`1e-7` becomes
`0.0000001`). Geo-URI altitude/parameters remain ignored. An empty or
whitespace-only plain label adds no location. Missing, empty, nonnumeric,
nonfinite or out-of-range coordinates reject the whole create with
`400 invalid_request`, without creating a post, revision or tags.

The preview endpoint also accepts an optional plain text/`geo:` URI `location`
POST field and uses the same converter. Invalid coordinates return a fixed
`400` text response, `Location coordinates are invalid`.

Plain location labels and coordinate `name` values are literal text, including
tags, quotes, ampersands and Unicode. They cannot add formatting, links or images;
coordinate locations retain their one generated OpenStreetMap link. Preview and
source queries preserve that text. This applies to new creates only; existing
posts are unchanged.

Only posts created from now on are converted this way. Stored posts are not
re-converted or migrated.

Titles and each category name must fit the underlying model fields (currently
255 characters for a title and 100 for a tag name). NUL and unpaired Unicode
surrogates are rejected, while valid multilingual text is accepted. Invalid
values return `400 invalid_request` before page, revision, log or tag writes;
the local form reports field errors. Values are never silently truncated.

Each create accepts up to 50 category entries and 4,096 Unicode characters
of category text in total. The local form counts every comma-separated slot
and measures the raw field, including commas and whitespace, before splitting
it. The handler counts every entry in the normalized list and measures the
sum of their lengths before validating individual category names. Blank
entries count toward the limits and are ignored when creating tags.

## Post identity and published dates

Creation serializes Micropub writes to the selected blog within the publication
transaction. It allocates an available sibling slug: the title-derived slug
first, then `-2` through `-100`, respecting Wagtail's slug length and normal page
validation/permissions. Titles without slug characters use `post`. Exhausting
those 100 candidates returns `400 invalid_request` without creating a page or
revision. Other page-creation workflows retain Wagtail's own validation; they do
not participate in this Micropub lock protocol.

Offset-aware `published` timestamps must be representable in UTC (years 1–9999).
Out-of-range UTC conversions return `400 invalid_request` before creating a page
or revision. Naive ISO timestamps are interpreted in Django's configured
`TIME_ZONE`. Missing or ordinary unparseable timestamps use the current time,
preserving the existing fallback policy. Normal explicit offsets remain valid.

## Source HTML fidelity

`q=source` returns `content: [{"html": "..."}]`, preserving paragraphs, emphasis,
links and entities without treating HTML as literal text. Supported `overview`
and `detail` content is serialized in order using Wagtail's public block APIs:
rich text (including headings/lists), code, and image choosers. Code exports
escaped `<pre><code>` HTML with its language and exact source whitespace. Image chooser blocks
export their original file URL and alternative text, without fetching media or
generating renditions. Resolved chooser instances are reused; the pinned cast
chooser's unresolved integer IDs are fetched in one batch across overview/detail
sections from the persisted page's database, including when exporting a draft.
Source reads create no page revisions.

After checking edit permission on the persisted page, source queries return
Wagtail's latest saved draft (title, body, tags and publication date) when one
exists. The returned entry URL stays the persisted page's canonical URL, even
when the draft changes its slug. Reading source neither publishes the draft nor
changes the live page or tags. Anonymous visitors continue to see published
content; unauthorized callers cannot read the draft.

Unsupported blocks (including structured weeknote links, galleries, embeds,
audio/video and unknown stored block types) or missing images reject the whole
source query with `400 invalid_request` instead of returning a truncated post.
Updates, deletes and undeletes remain unsupported.

HTML imports use the same safe image allowlist as photo-property blocks, keeping
source-image URLs/alt text during a new create without downloading media; only
photos uploaded through Micropub become image blocks. Code
imports/preview use django-cast's `source` field; HTML code whitespace is kept.
These changes do not republish or rewrite historical posts.

Rich text follows Wagtail's public HTML rendering: a link to a deleted page or
document may become an anchor without a target. The explicit missing-image
rejection applies to image chooser blocks; it does not validate every embedded
rich-text reference. Preserve the original source separately when repairing
such historical references.
