IndieWeb: Micropub and Webmention
=================================

Micropub publishing
-------------------

Posts created through the Micropub endpoint (``/indieweb/micropub/``, IndieAuth
token) and the local form (``/indieweb/micropub-form/``) both go through
``homepage.micropub.handler.CastPostMicropubHandler``.

Target blog
   Clients choose the blog with the ``mp-channel`` property, using the blog slug.
   ``q=channel`` / ``q=config`` list the blogs the token owner may publish into.
   Without ``mp-channel`` the blog named by ``MICROPUB_DEFAULT_BLOG_SLUG``
   (environment variable, default ``ephes_blog``) is used. There is no fallback
   to another blog; an unknown, non-live or ambiguous slug rejects the request.
   The local form offers a blog selector limited to publishable blogs (blogs
   whose slug is shared by another live blog are never offered). Discovery uses
   Wagtail's shared per-user permission cache. A database query-count regression
   compares one and fifty blogs with inherited group permissions, denied branches,
   inactive users, superusers, drafts and duplicate slugs; SQL stays bounded.
   Switching the local form to Note hides the title and omits it from submission.
   Switching back to Article restores the typed title.

Permissions
   The posting user needs Wagtail page permission to add *and* publish pages
   below the target blog (grant ``Add`` and ``Publish`` on the blog via a group
   in the Wagtail admin, or be a superuser). Inactive users never qualify.
   After acquiring the parent-row lock for creation, the handler rechecks the
   selected blog's identity, live status and unique slug, then loads a fresh user
   and runs Wagtail's add/publish checks again. Unpublication, renaming,
   deactivation or permission revocation committed during the wait refuses the
   create before any child or revision is written. This admission check does
   not lock all permission/group rows against subsequent administrative edits.
   Rejected requests create nothing; the endpoint answers ``400
   invalid_request`` and the form shows a generic error without exception text.

Publication
   A Micropub post is published the way the Wagtail admin publishes a page:
   body and categories are applied first, **one** revision is saved, and that
   revision goes live through Wagtail's revision API (``revision.publish()``).
   The live revision therefore contains the tags, so restoring or republishing
   it keeps them, and the usual publication effects run exactly once: the
   ``wagtail.publish`` log entry, the ``page_published`` signal and with it
   django-cast's media preparation and the outgoing webmentions of
   ``homepage.core.webmention_integration`` (see `Outgoing webmentions`_).
   Everything except the webmention delivery runs in one transaction. If a
   category is not text, tags cannot be applied or the publication is refused,
   nothing is created, no webmention is sent and the endpoint answers ``400
   invalid_request`` (or ``500`` for an unexpected error).

Drafts and private posts
   ``post-status`` ``draft`` saves the post like "Save draft" in the Wagtail
   admin: one revision, not live, no publish log entry, no ``page_published``
   and so no webmention. The page answers ``404`` to visitors and is missing
   from lists, feeds, search, API and sitemap. The answer is ``201`` with the
   later address in ``Location``. Publish the draft in the Wagtail admin.
   Posting a draft needs the same permissions as publishing. The post date is
   the time of the draft unless the client sends ``published``. A photo uploaded
   with a draft is a public file under a random name, as every Micropub upload.

   The site has no private or unlisted posts. ``visibility`` with any value but
   ``public`` and ``post-status`` with any value but ``published`` or ``draft``
   are refused with ``400``; the JSON answer names the supported values in
   ``error_description``. Nothing is saved, not even an uploaded photo. This
   holds for form and JSON requests. Until 2026-12-22 both properties were
   ignored and such posts went live at once.

Content
   ``content: [{"html": ...}]`` is sanitized HTML and ``content: [{"text":
   ...}]`` is literal text. A bare string (form-encoded request or the local
   form) counts as HTML only if it contains ``<p>``, ``<br``, ``<div``, ``<h``,
   ``<ul``, ``<ol``, ``<blockquote`` or ``<pre``; otherwise it is plain text
   and angle brackets and ampersands are shown literally, including inline
   tags such as ``<a>`` or ``<em>``. In HTML, text and inline tags outside a
   block element are kept in order as their own paragraphs instead of being
   dropped. A line break is stored as ``<br/>``, the only form Wagtail's editor
   opens. In plain text a fenced code block (three backticks) becomes a code
   block; its language may contain any characters except spaces and backticks,
   for example ``c++`` or ``objective-c``. A code block without a language
   is stored as ``text``, because the CMS requires one. Paragraphs inside a
   quote or list item become text separated by an empty line, since saving
   in the CMS would move them out of the quote or list. A quote is split
   around lists, headings, rules and quotes inside it. A title longer than
   255 characters, a category longer than 100 characters, or either
   containing NUL or an unpaired surrogate is rejected with ``400
   invalid_request`` (a field error in the form) before anything is written;
   nothing is truncated. This applies to posts created from now on; stored
   posts are not converted again. Details are in
   ``homepage/micropub/README.md``.
   Each create accepts up to 50 category entries and 4,096 Unicode characters
   of category text. The form checks the raw field, including commas and
   whitespace, before splitting it. The handler checks the sum of the lengths
   of the normalized entries before validating individual names. Blank entries
   count toward both limits.

Logging
   The endpoint is authenticated and receives private text, so property
   **values** never reach the logs: no content, title, slug, category, photo URL
   or channel value, and no exception text or traceback that could quote them.
   The handler logs the names of the known properties it received (unknown
   names only as a count), the number of categories and photos, the ids of the
   created post and its blog, and for a failure the exception class
   (``Micropub create failed: MicropubTargetError``). django-indieweb logs the
   message of a rejected request and the traceback of an unexpected error, so
   the handler lets only its own errors (fixed messages) through and replaces
   every other exception with one that names the original class and carries no
   message, cause or context: ``MicropubContentError`` for a ``ValueError``
   (``400``), ``MicropubInternalError`` otherwise (``500``). There is no
   setting that turns payload logging on. The webmention diagnostics name the
   published page by id and each target reduced to scheme, host, optional port
   and path, without query string, fragment, credentials or error text. Target
   diagnostics escape non-printable characters and fit in 256 characters,
   including the trailing ``...`` when truncated. Wagtail's own
   ``INFO`` lines for a created or published page contain the page title, as
   they do for pages handled in the admin; production logs from ``WARNING`` up.

Photos
   Each ``photo`` appears at the start of the post. A photo that was uploaded,
   with the post or to the media endpoint, becomes a Wagtail image and an image
   block, as if it had been added in the CMS: the post opens in the editor,
   keeps the photo when it is saved and shows it in the usual sizes. An
   uploaded photo inside HTML content (``<img>`` directly in a paragraph) is
   treated the same way; the text around it is split into paragraphs.

   The image is a copy with the title of the post, the alternative text as its
   description and the posting user as uploader. The upload stays at the
   address the client got. The user needs no extra permission for images. If
   the post is refused, no image is left behind.

   Form clients send the alternative text in ``mp-photo-alt`` at the same
   position as the photo (``photo[]`` / ``mp-photo-alt[]``). In JSON with a ``properties`` envelope
   ``mp-photo-alt`` is an array of strings, aligned with ``photo``; flat JSON
   may give a single string, which django-indieweb wraps in a list like every
   other flat property. A photo with no entry at its position gets an empty
   description; the page then uses the title of the image, which is the title
   of the post, as for every Wagtail image. ``manage.py content_audit`` lists
   such images. An alternative text of more than 255 characters for an uploaded
   photo is refused with ``400``, and so is an uploaded photo that is damaged or
   no longer stored. An ``mp-photo-alt`` that is not an array of strings (a
   string inside ``properties``, a number, a ``null`` element) is rejected with ``400 invalid_request`` and creates nothing.
   JSON clients can also send ``{"value": url, "alt": text}`` (``alt`` must be
   a string when given). Any other photo shape (other keys, numbers, lists) is
   rejected with ``400``. Multipart clients can upload files as ``photo`` or
   ``photo[]``; a file in any other field, such as ``audio`` or ``video``, is
   rejected with ``400``. A photo or file is never dropped silently.

   A picture given by an address elsewhere is not downloaded. It stays an
   ``<img>`` in a paragraph, with an empty ``alt`` if there is no alternative
   text. So does an uploaded GIF, because an image block shows only a still
   picture of it, and an uploaded photo deeper in the HTML, for example inside
   a link or a list. The Wagtail editor shows such a picture as the character
   🖼 in the text. It can be moved or deleted like a letter, and saving writes
   the picture back as it was. A link around a picture belongs to that
   character, with the text in it, and cannot be edited there. A link added
   over the character replaces the picture. Posts from before 2026-12-22 are
   not changed, so their photos are such paragraphs too.

Media endpoint and configuration
   The handler's configuration has no ``media-endpoint`` of its own.
   django-indieweb fills it with its media endpoint
   (``/indieweb/media/``, token scope ``media``), which stores uploads in the
   default storage, so ``q=config`` and ``q=media-endpoint`` name that URL.
   ``syndicate-to`` is empty: posts are not syndicated.

GPS position of uploaded photos
   Uploads are publicly readable. A photo sent to the media endpoint or as a
   file with the post is therefore stored without its GPS position
   (``INDIEWEB_MEDIA_SANITIZER``, ``homepage.micropub.media.remove_gps``,
   which uses the same function as django-cast's Wagtail images). Rotation,
   colour profile and the other EXIF fields stay; a photo without a GPS
   position is stored byte for byte. A photo that cannot be cleaned is refused
   with ``415 invalid_request`` and nothing is stored: an unreadable file, a
   file with a GPS position and several pictures (some phones add a second
   picture for HDR), a position in XMP metadata, more than 50 million pixels.
   Export such a photo without location, or as a plain JPEG, and send it
   again. The same rules apply when a Wagtail image is made of an upload, so a
   post that names an upload from before 2026-12-22 gets an image without
   position, or ``400`` if the photo cannot be cleaned. Audio and video files are stored as they are, so a **video
   keeps the position** its camera wrote. Photos given by an address elsewhere
   are not downloaded and not changed, and neither are uploads stored before
   2026-12-22.

Test command
   ``manage.py test_micropub`` creates a post through the handler and
   publishes it, which also sends webmentions. Outside of ``DEBUG`` it
   refuses (exit code 1) unless ``--publish`` is given. A missing user or a
   handler error ends with a ``CommandError`` and exit code 1.

Content sanitization
   The content converter sanitizes every paragraph block with ``nh3`` (a
   runtime dependency) against its tag allow-list before storing it; there is
   no fallback that stores unsanitized HTML.

Line breaks of older posts
   Until 2026-12-22 line breaks were stored as ``<br>``, and the CMS answered
   with a server error when such a post was opened. ``manage.py
   close_line_breaks`` rewrites ``<br>`` to ``<br/>`` in the text blocks of all
   posts, on the page and in its latest revision. Nothing else changes: no new
   revision, no publication, no other markup, and code blocks are left alone.
   Without options it only counts::

       python manage.py close_line_breaks
       python manage.py close_line_breaks --apply --backup /path/line-breaks.json

   The backup file must not exist yet. It holds the previous text of every
   changed block, possibly of private posts, and is readable only by its
   owner. ``--restore /path/line-breaks.json`` counts the blocks it would put
   back, ``--restore /path/line-breaks.json --apply`` does it; a block that was
   edited since stays as it is.

Source queries
   ``q=source&url=...`` resolves the URL through the Wagtail page tree (using
   Wagtail's hostname/port site selection and the percent-decoded path) and
   returns the post only when the token owner has Wagtail edit permission on it.
   Right before the source handler runs, django-indieweb rechecks the bearer
   token's identity, active owner, expiry and required scope on the write
   database and refuses a revoked or changed token.

Unsupported actions
   Only creating posts and ``q=source`` lookups are supported. The Micropub
   ``update``, ``delete`` and ``undelete`` actions are rejected with ``400
   invalid_request`` and change nothing, so clients such as Quill no longer
   report a deletion that did not happen. That includes turning a published
   post back into a draft, for which Micropub defines no behaviour. Edit or unpublish posts in the
   Wagtail admin instead.

IndieAuth sign-in
-----------------

``/indieweb/auth/`` is the IndieAuth authorization endpoint for
``https://wersdoerfer.de/jochen/`` (``INDIEWEB_ME_URL``). With
``INDIEWEB_BIND_ME_TO_USER`` (on by default; the environment variable of the same
name can turn it off) a sign-in may only claim the logged-in account's own
profile URL, the django-indieweb ``Profile.url``. Another logged-in account that
starts a sign-in elsewhere with Jochen's ``me`` gets ``400 invalid me``, and so
does an account without a profile URL. Jochen's profile URL must therefore stay
exactly ``https://wersdoerfer.de/jochen/`` (checked read-only on production and
staging on 2026-11-18). The check runs when a sign-in is started and confirmed;
tokens that already exist keep working.

Outgoing webmentions
--------------------

The source URL is always that of the main site (``/blogs/...``), also when the
post is published in the CMS of the portfolio host, which serves its own pages
from ``/``.

Publishing a django-cast ``Post`` or ``Episode`` sends webmentions to the
external URLs its content links to
(``homepage.core.webmention_integration``, on Wagtail's ``page_published``
signal). A webmention tells a third-party endpoint the URL of the page and that
the page links to it, so two rules apply:

Only public pages
   A page with a Wagtail view restriction (login, password or group) is never
   announced. The restriction can sit on the page itself or on any ancestor,
   for example a private blog. Such a page is not rendered for link discovery
   and no request leaves the server. Publishing it again after the restriction
   has been removed sends its webmentions; removing the restriction alone does
   not. Cycles and missing source pages in the alias chains of the page or
   its ancestors leave visibility unresolved. Publication proceeds without
   scheduling delivery.

Only committed publications
   The ``page_published`` receiver uses the publishing database to resolve a
   base page to its Post or Episode and check access restrictions before
   registering a ``transaction.on_commit`` callback. The callback queues the
   delivery after the outermost open transaction on that database commits. The
   caller controls that transaction.

   * a Micropub post is published inside the handler's own transaction, so its
     webmentions are queued after that transaction has committed;
   * with ``ATOMIC_REQUESTS`` (the default in ``config/settings/base.py``, used
     for local development and tests) it is the request;
   * ``config/settings/production.py`` replaces the database setting and sets
     ``ATOMIC_REQUESTS = False`` on purpose, so in production it is the
     transaction the publishing code itself opened, and the delivery can be
     queued before the admin request has finished. Turning it on would move
     that to the end of the admin request; that is an owner decision;
   * when the publishing connection is in autocommit, ``on_commit`` queues the
     delivery at once, inside the signal receiver, after Wagtail has saved the
     page as live. There is nothing left to roll back in that case.

   A publication that is rolled back announces nothing. At delivery time the
   specific page and access restrictions are read from the publishing database
   before rendering and again just before invoking the sender. Delivery skips
   pages that were deleted, unpublished, restricted or replaced by a newer live
   revision, including changes during rendering. It also skips delivery if
   the canonical source URL changed or disappeared during rendering, for
   example when the page moves to another blog or its site gets another
   hostname. Both URL resolutions read the site root paths from the publishing
   database directly, bypassing Wagtail's shared cache. A newer publication has
   its own delivery.

Sent by the worker
   Publishing does not wait for other servers. The task
   ``homepage.core.webmention_tasks.deliver_webmentions`` renders the page and
   sends its webmentions in the same ``cast_transcripts`` worker that processes
   received ones, one task at a time. A delivery therefore waits behind a
   running transcript job, and without a running worker nothing is sent. The
   checks above run when the task starts, however long it waited. Publishing
   the same revision again while its delivery still waits adds no second task.

Delivery is best effort. A failure while queueing, rendering or sending does not
fail or undo the publication. It is logged at ``WARNING`` as ``Webmention
delivery could not be queued for page <id>: <exception class>`` or ``Webmention
delivery failed for page <id>: <exception class>``; the task itself then still
counts as successful. If logging fails, publication still succeeds and later
commit callbacks can run. There is no automatic retry. Publish the page again to
resend. A linked page that cannot be reached counts as a failed webmention in the
worker's output and has a row in the outbound history; a page without a
webmention endpoint is left out.

Receiving webmentions
---------------------

``POST /indieweb/webmention/`` does not fetch the source page. It validates the
request, stores the webmention as ``pending``, queues
``homepage.core.webmention_tasks.process_webmention`` and answers ``202
Accepted`` with a ``Location`` header for the status page
(``INDIEWEB_WEBMENTION_ENQUEUE`` in ``config/settings/base.py``). The task
fetches the source, checks that it links to the target and stores the result.

Shared worker
   The task runs on the ``cast_transcripts`` Django Tasks backend, so the
   transcript worker (see :doc:`deploy`) processes it. There is one worker and
   it runs one task at a time: a webmention waits behind a running transcript
   job, which can take hours for a long episode, and stays ``pending`` until
   then. Without a running worker nothing is processed; in local development
   start one with ``uv run python manage.py db_worker --backend
   cast_transcripts``.

Failed tasks
   A source that cannot be fetched or does not link to the target marks the
   webmention ``failed``. If the task itself fails (for example the database is
   unavailable, or no parse slot became free within the wait), the task result
   is ``FAILED`` in the Django admin under ``Tasks Database Backend``,
   the webmention stays ``pending`` and nothing retries it. A sender that
   submits the same source and target again queues it again.

Hiding a webmention
   Set its status to ``spam`` in the Django admin. It stays hidden when the
   source sends it again; any other status is overwritten then.

Rate limit
   ``INDIEWEB_RATE_LIMITS`` allows 60 requests per client address and HTTP
   method to ``/indieweb/webmention/``; further requests get ``429`` with
   ``Retry-After`` and queue nothing. In production the client address is the
   ``X-Forwarded-For`` entry appended by Traefik
   (``INDIEWEB_RATE_LIMIT_TRUSTED_PROXY_HOPS``). The counters live in the
   ``default`` cache. In production that is the file cache in
   ``DJANGO_CACHE_LOCATION``, which all gunicorn workers share.

   Status polling at ``/indieweb/webmention/<status_token>/`` uses the
   ``webmention_status`` limit: 120 requests per client address and HTTP
   method (GET and HEAD separately) per 300 s; excess requests get ``429``
   with ``Retry-After``.

   The window is fixed: it starts with a client's first request and ends 300 s
   later, whatever the cache ``TIMEOUT`` (600 s) is. Further requests,
   including rejected ones, do not move its end, so a client that keeps
   sending is admitted again once the 300 s are over. ``Retry-After`` is the
   time left to that end, rounded up to whole seconds and at least 1. Two
   limits of the file cache remain:

   * It does not count atomically, so simultaneous requests of one client can
     be counted as one.
   * Page-cache entries share the cache. When it reaches ``MAX_ENTRIES``
     (10000) a random third is removed, which can reset a counter early.

   If the cache cannot store a counter at all, the request is rejected with
   ``429``.

   With ``DJANGO_NUM_PROXIES=0`` every request is counted under Traefik's
   address.

Webmention targets
------------------

``homepage.webmention_config.CastURLResolver`` accepts targets on the current
site's domain (``localhost:8000`` when the Django site domain is ``localhost``):

* ``/jochen/`` – the personal page (the view returns 404 while no ``jochen``
  user exists).
* ``/blogs/{blog}/`` – the blog, if it is a live, public child of the Wagtail
  site root.
* ``/blogs/{blog}/{post}/`` – the live, public post with that slug *below that
  blog*. For podcast episodes, Cast's registered ``.../twitter-player/`` and
  ``.../transcript/`` routes also resolve to the post. The transcript route
  requires a Podlove transcript artifact. Unknown subpaths are rejected.

Drafts, pages with view restrictions (or below restricted pages), and posts
with the same slug in another blog are not valid targets.
The resolver looks up the blog, post, and view restrictions in the database
of the selected Wagtail site.

django-indieweb does not call this resolver: it never reads
``INDIEWEB_URL_RESOLVER``, and no homepage code loads the class yet. Received
Webmentions are therefore not checked against these rules; so far only the
tests use them.

Displaying webmentions
----------------------

The display groups likes, reposts, replies and mentions in that order. Each
legacy type gets one section after the preferred types, ordered by its type
key. Within a section, entries appear newest first by publication date,
falling back to creation date. Entries without either date appear last.
Entries with equal dates and entries without dates keep their input order.

The templates in ``homepage/templates/indieweb/webmention_types/`` override
django-indieweb's per-type templates (like, reply, repost, mention). Like the
upstream templates, they must keep this policy for remote content:

* Every link to a remote author or source URL carries
  ``rel="nofollow noopener ugc"`` and ``referrerpolicy="no-referrer"``, so
  visitors' post URLs are not sent to the remote site.
* Every remote avatar ``<img>`` carries ``referrerpolicy="no-referrer"`` and
  ``loading="lazy"``, so the avatar host does not learn which post is viewed.

``homepage/tests/test_webmentions.py`` renders each override and fails if a
remote link or avatar lacks these attributes.

Micropub creation safety
------------------------

Repeated titles receive distinct sibling slugs, with a bounded 100-candidate
allocation inside the publication transaction. Slug-empty titles use ``post``.
Naive ISO publication dates use the configured timezone; missing/unparseable
dates use the current time. ISO dates whose timezone interpretation overflows
UTC are rejected before any page/revision is created. See
``homepage/micropub/README.md`` for the allocation and date contracts.

Micropub source fidelity
------------------------

Source queries return a structured HTML content value. Rich text, headings,
lists, code and image choosers retain their content in overview/detail order.
Unsupported or missing blocks reject the query rather than silently omitting
content. After checking edit permission on the persisted page, source queries read
Wagtail's latest saved draft when present, while keeping the persisted canonical
URL. Live content and tags remain unchanged. Resolved image chooser instances
are reused, and legacy integer values are batch-loaded across sections.
Query-budget regressions exercise 1 and 20 distinct synthetic images through
the actual serializer and Micropub endpoint. Source queries remain read-only; see ``homepage/micropub/README.md``
for the supported block and HTML round-trip contracts.
