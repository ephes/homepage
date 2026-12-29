Media, documents and static files
=================================

Media storage
-------------

Uploaded media (images, renditions, audio, video, documents) live in the S3
bucket and are served from the CloudFront domain. The ``default`` and
``production`` storages use ``CustomS3Boto3Storage`` from
``homepage/core/storage.py``: every object is written ``public-read`` and an
upload with an existing name gets a fresh name instead of replacing the
object. The backend lives outside ``config.settings`` on purpose: Django
imports a storage backend by its dotted path on first use, and a path into a
settings module would execute that module inside the running site (the old
path into ``config.settings.local`` switched the shared template options to
debug in production). ``homepage/tests/test_production_storage.py`` resolves
the storages with the production settings in a fresh interpreter and checks
that.

Every object written from now on carries
``Cache-Control: max-age=604800, s-maxage=604800, must-revalidate`` (one
week, ``AWS_S3_OBJECT_PARAMETERS`` in ``config/settings/base.py``).
Objects uploaded before December 2026 keep their metadata and have no
``Cache-Control``; rewriting them is a separate operations decision.

Document uploads
----------------

Wagtail documents (``wagtaildocs``) are stored in the media bucket and served
from the media origin. ``WAGTAILDOCS_EXTENSIONS`` in
``config/settings/base.py`` limits uploads to formats a browser does not run
as a page on that origin: ``csv``, ``docx``, ``epub``, ``key``, ``odp``,
``ods``, ``odt``, ``pdf``, ``pptx``, ``rtf``, ``txt``, ``xlsx`` and ``zip``.
An ``.html``, ``.svg``, ``.xml`` or ``.js`` upload is rejected as an
unsupported document format, in the admin and in the document chooser; the
upload form lists the supported formats.

Wagtail checks the extension case-insensitively and does not look at the file
content. When the allowlist was introduced (December 2026) production held
four documents (``.key``, ``.pdf`` and two ``.zip``), all in allowed formats.
Existing documents with another extension stay in place and keep being
served. Their title, tags and collection stay editable: the document
form base (below) skips the extension check while a document keeps its stored
file. A new file for such a document must have an allowed extension.

The stored ``Content-Type``
~~~~~~~~~~~~~~~~~~~~~~~~~~~

django-storages would write the browser's ``Content-Type`` header to the
public object, so ``slides.pdf`` sent as ``text/html`` would be served as a
page. ``CustomS3Boto3Storage`` sets the type of every object under
``documents/`` (Wagtail documents) and ``wagtail_uploads/`` (files the bulk
uploaders of documents and images stage) from the table
``UPLOAD_CONTENT_TYPES``, by the last suffix of the stored name. A suffix that
is not in the table, such as ``key``, gets ``application/octet-stream``.
Because the storage sets it on every write, the type also holds when Wagtail
copies a staged upload into ``documents/``. No ``Content-Disposition`` is set,
so a PDF still opens in the browser. A staged image is written as
``application/octet-stream`` too; Wagtail only reads it back to create the
image under ``original_images/`` and then deletes it. Other media (images,
renditions, audio) keep the django-storages default. A name the storage had
to reduce to a bare suffix and then rename on a collision (e.g. two uploads
named ``🎙.pdf``) also ends up as ``application/octet-stream``: it downloads
instead of opening inline, which is safe. Give uploads a name with at least
one ASCII letter or digit before the suffix.

Bulk uploads
~~~~~~~~~~~~

Wagtail checks the extension on every save of a document, including a title
change. The bulk upload's edit forms carry no file field, and Django would
answer the check's error on that missing field with a server error. The
document form base (``WAGTAILDOCS_DOCUMENT_FORM_BASE``,
``homepage/core/document_forms.py``) drops that one error in forms without a
file field and in the edit form of an existing document when no new file is
submitted: a staged file was checked when it was uploaded (an upload with a
file error is rejected before it is staged), and an existing document's file
is not changed there. A file is staged when another field of the upload
fails, e.g. a submitted title over 255 characters.

Wagtail copies a staged file into the document only after the edit form is
valid, and that form has no file field. The form base therefore looks up the
staged file of its upload (Wagtail names the form ``uploaded-document-<id>``)
and checks its last suffix against the current allowlist, by the same rule
as the ``Content-Type`` table (a name reduced to ``.pdf`` counts as ``pdf``):
a file staged before the allowlist, or before an extension was removed from
it, gets a form error and stays staged until it is deleted. A reduced name
that was also renamed on a collision (``.pdf_<random>``) is rejected the same
way; upload it again under a name with a letter or digit before the suffix. When the allowlist was introduced
production held no staged document upload.

Adding a format
~~~~~~~~~~~~~~~

Add the extension to ``WAGTAILDOCS_EXTENSIONS`` and its type to
``UPLOAD_CONTENT_TYPES``; ``homepage/tests/test_document_extensions.py`` fails
when an allowed extension other than ``key`` has no fixed type. Never add a
type a browser runs as a page (HTML, SVG, XML, JavaScript).

WhiteNoise and the security middleware
--------------------------------------

In production WhiteNoise serves ``/static/`` from
``whitenoise.middleware.WhiteNoiseMiddleware``, listed exactly once and
directly after ``django.middleware.security.SecurityMiddleware``
(``config/settings/production.py``). Static responses therefore get the
headers of ``SecurityMiddleware`` (``X-Content-Type-Options: nosniff``,
``Referrer-Policy``, ``Cross-Origin-Opener-Policy``) and its HTTPS redirect,
but leave before the CSP middleware and carry no CSP header (see
:doc:`csp`). ``homepage/tests/test_production_middleware.py`` checks the order
and the headers.

Browsers keep a static file for good if its name has a checksum, and any other for a
minute (``WHITENOISE_IMMUTABLE_FILE_TEST`` in ``config/settings/production.py``). That covers the
checksums of Django and those of the theme builds, whose scripts load each other
without Django's checksum. A theme with a new build folder has to be added there and in
``homepage/tests/test_production_static_cache.py``.
