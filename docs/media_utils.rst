Audit public post content
=========================

Run the read-only editorial audit on a local production database copy::

    uv run python manage.py content_audit
    uv run python manage.py content_audit --blog ephes_blog --since 2026-01-01 --limit 20 --json

Each blog summary counts scanned posts, checked images, missing image descriptions
and missing search descriptions. Findings include the Wagtail edit path and
image IDs. Drafts and pages under view restrictions are excluded. The optional
date includes the whole first day in the site timezone, using the visible date.
The limit selects the newest posts per blog before checking for findings.

Direct and gallery references to the same image count once per post. Both roles
are listed when they overlap. Supply the library image description for these
findings. Wagtail 8.1 uses the title when the description is empty; the report
distinguishes a title fallback from an empty or whitespace-only rendered alt.
A cover counts separately because its alt text belongs to the post, or to the
blog when the post inherits its cover. Edit that owner's cover alt text.
Enter a missing search description in the post's Promote tab.

To prepare a worklist of image and cover edits, run::

    uv run python manage.py content_audit --by-image
    uv run python manage.py content_audit --by-image --blog ephes_blog --limit 20 --json

Each entry lists the image ID, its roles and all affected post IDs within the
selection. A shared library image needs one description across blogs. A blog
cover needs one edit on the blog for all posts inheriting it. Each post with
its own cover has a separate alt text to edit, even when it uses the same
image. In JSON, ``image_tasks`` identifies each edit by ``owner_type`` and
``owner_id``. An ``empty_alt`` value of ``false`` indicates a title fallback.
Use the default post report for missing search descriptions.

Issue #26 comment template (fill in after reviewing the images)::

    Blog and audit filters:
    Posts checked / images checked / missing descriptions:
    Post title and admin edit path:
    Image ID and role (direct, gallery, post cover or blog cover):
    Proposed description or reason to keep the image decorative:
    Proposed search description, if missing:
    Editor and review status:

Regenerate missing renditions
=============================

When rendition files were deleted from s3, regenerate them for one or more blogs:
 * uv run python manage.py regenerate_broken_renditions ephes_blog other_blog

To size a repair before a maintenance window, run::

    uv run python manage.py regenerate_broken_renditions ephes_blog other_blog --check-only --limit 20

The check counts existing rendition rows whose files are present, missing or
unknown. Each blog's summary includes all its selected images. The final total
counts a shared image's renditions once across all blogs. Missing files alone
give exit status zero. If any storage lookup fails, the command prints the
counts and exits with an error. The check only reads rows and tests file
existence. A later repair checks storage again.

The repair command checks every post of each blog, including gallery images, and prints a
summary per post and per blog. Use ``--limit N`` to check only the newest ``N`` posts
of each blog; without it nothing is skipped. Before accessing storage, the command
checks that every requested slug identifies exactly one blog. After validation,
it scans blogs in first-argument order, once per page ID. Slug lookup, posts,
images, galleries, rendition reads and attachment use the rendition model's
Django write route. That database must contain the full page and media data.
If a slug is shared across page trees, use the reported Wagtail page IDs and tree paths to identify
the intended blog in the admin. Repair by slug requires a unique blog slug.

The scan fetches direct images, galleries and gallery images in post batches of
up to 100. An image shared by direct slots, galleries, posts or requested blogs
is checked once per invocation, using its database alias and primary key.
Rendition queries and storage checks scale with unique images and their
renditions. The final ``checked images`` count
reports unique images attempted. Repair/error/cache-pending counts belong to the
first post/blog that encounters the image; later references add no duplicate
outcomes. Unknown and failed images are not retried within the same run. A new
invocation checks them again. Calling ``regenerate_renditions_for_post(post)``
directly still works and deduplicates that post's direct/gallery overlap; callers
may pass a shared ``seen_images`` set to extend that scope across posts.

The command reports repair problems and cache-purge retry IDs after each image.
Post, blog and invocation summaries keep counts. On Ctrl-C, stderr also shows
partial totals for completed images, including those in the current post, and
for renditions already committed in the interrupted image. Their cache-purge
retry IDs are printed and committed repairs stay attached. Rerun the repair scan
to check unfinished images.

A rendition with an empty stored filename is treated as missing without a storage
lookup for that name. For a nonempty filename, the storage backend must confirm
that the file is absent. If the storage cannot answer (throttling, an outage, denied access), the
rendition is reported as ``unknown`` and neither deleted nor replaced. A missing
rendition keeps its database row: the new file is generated first and then attached
to that row. Before attachment the storage backend must confirm the saved
name exists. The command checks the byte count when size metadata is available.
Readback requests up to the generated byte count plus one byte to verify exact
end of file, including when size metadata is unavailable or stale. The stored
bytes must also match the generated file's SHA-256 digest. A failed check
leaves the row unchanged. Repairs use a distinct
``repair-<random-id>`` filename, preserving existing storage objects. The row save runs inside a top-level database transaction,
so even a save hook that writes and then raises leaves the old row intact.

If verification or attachment fails or receives Ctrl-C, the command deletes the
acknowledged replacement only after establishing ownership and checking that no
rendition row references it. A storage backend that returns a different name makes ownership
uncertain: that object is retained and its name is reported for recovery. Failed
reference checks or deletion also retain the primary error and report the cleanup
name/error. Inspect those named objects before removing them manually. A forced
process exit or a storage write that raises before returning a name can still leave
an object behind. Before rendering, the stored focal point key must match the
source image stored on the writer database for the selected filter. Wagtail can
retain rows for earlier crops after a focus edit. Each skipped row is listed on stdout
and excluded from the repair and failure totals. At attachment the command locks the
source image and then the rendition on the writer database, the order Wagtail's image
replacement uses. The rendition lock does not wait: while another change (such as an
image deletion) holds the row, the repair reports a retryable failure and removes its
own output. A change to the source
filename, file hash, dimensions or filter-dependent fields prevents attachment.
For example, moving the focal point invalidates a fill crop, while a width-only
resize can still be repaired. The rendition row's
observed file, image, filter, focal point and dimensions are compared with current
values. A concurrent replacement wins; the losing repair reports a conflict and
compensates its own unreferenced output. After the row comparison, the command
checks a nonempty original storage key again under the row lock. If the original file
has returned or storage cannot confirm absence, the row stays unchanged and the
same cleanup rules apply. External storage writers can still change an object
after that final check.

The command exits with an error when a rendition could not be checked or regenerated.
Those renditions are listed on stderr and left unchanged, so it is safe to simply run
the command again.

Cache invalidation runs after commit on the rendition’s database alias. If a
purge fails, the usable replacement stays committed and counts as regenerated.
Independent repairs continue.
The command exits nonzero and reports the database alias and ID for each
``cache purge pending`` rendition. The retry purges cache keys without allocating
files::

    uv run python manage.py regenerate_broken_renditions --retry-cache-purge 123 456 --database=default

Use the explicit ``--database`` alias reported by repair. The retry reads the
current rows on that alias in batches of up to 100 IDs and purges their cache
keys in the order the IDs first appear. Group IDs by alias and retry each alias
separately. Deleted rows are reported and skipped. The retry
exits nonzero only for renewed purge failures and lists those IDs with the alias
for the next attempt. Retry accepts no blog slugs or limit.

Run the repair command and its helpers with autocommit enabled on the rendition
database. An open transaction causes repair to raise ``CommandError`` before
accessing rendition storage. Call the helper outside the transaction so each
replacement commits before its cache is purged. Standalone helpers also require
the source post or image to have been loaded from the rendition writer.

JPEG quality search
===================

Run ``scripts/cjpeg-dssim.sh mozjpeg path/to/image.jpg`` (or use ``jpegoptim``
as the encoder). The search accepts a measured DSSIM score at or above the
lower bound and below the upper bound. The first trial uses quality 80. A score below the band
narrows the remaining range (initially 1–100) to lower qualities. A score at
or above the upper bound narrows it to higher qualities. When the score at 80 calls for lower quality, the next trial uses 48.
Five further measurements can distinguish all 31 qualities between 48 and 80.
Elsewhere the search uses the midpoint of the remaining range, rounding in the
direction of the search when the midpoint falls between two integers.
If the range is empty or seven measurements have been made without a hit,
the script uses the measured quality closest to the band, keeping the first
on a tie. This search assumes that increasing quality generally lowers DSSIM.
Local reversals and the trial limit can leave a better quality unmeasured.
The source is decoded once into a private temporary PNG shared by all trials.
Each trial encodes one private JPEG in the temporary directory alongside the reference.
The search keeps at most the current trial and the best JPEG so far. It publishes
the exact bytes of the winning measurement without running the encoder again.
The script removes temporary files on exit, including ordinary interrupts.
The default output is ``image_cjpeg_dssim.jpg``. Set ``OUTPUTFILESUFFIX`` to an
empty string in the script to replace the source. The script stages and
validates the JPEG before replacing the destination. An existing file's mode
is preserved, and new files follow the current umask. A failed comparison or
a missing or invalid DSSIM score stops the search before output is written.

Video width and height
======================

Print video dimensions in presentation orientation for a local file or a URL:
 * uv run python scripts/get_video_data.py path/to/video.mp4
 * uv run python scripts/get_video_data.py "https://media.example/video.mp4?signature=..."

The output is one line, ``<width> <height>``. By default, the values are the stream's
frame dimensions, with the axes swapped for an explicit quarter-turn (90 or
270 degrees). Display-matrix rotation takes precedence over a legacy
``rotate`` tag. Native portrait frames keep their orientation without
rotation.

For layout dimensions in square pixels, use::

    uv run python scripts/get_video_data.py --display-size path/to/video.mp4

This mode multiplies the frame width by the sample aspect ratio (pixel width
divided by pixel height), leaving frame height fixed. It rounds to the nearest
whole pixel, with halves rounded up and a minimum width of one pixel, before
applying rotation. A 720×576 frame with a 16:15 sample aspect ratio gives
``768 576``, or ``576 768`` with a 90-degree rotation. A missing or invalid
ratio (including a zero numerator or denominator) uses square pixels.

The path or URL is passed to ``ffprobe`` as the value of ``-i`` in an argument list and
never through a shell. Quotes, spaces, ``$(...)`` and backticks are therefore plain text,
and inputs may start with ``-``. For a file named exactly ``--display-size``,
use ``./--display-size``. Use a path or URL you trust anyway:
ffprobe opens whatever it names.

The script requests frame dimensions, sample aspect ratio and rotation metadata as JSON for the
first video stream selected by ``ffprobe -select_streams V:0``. The selector
skips attached pictures, thumbnails and cover art. Cover-only inputs produce
the same no-video error as audio-only inputs. The script uses POSIX pipes and
accepts reports of up to 64 KiB.

The input is never printed and ffprobe's own messages (which repeat it) are discarded, so
a signed URL does not end up in the terminal scrollback or in logs. Errors go to stderr
without the input and the exit status is 1: ffprobe missing, ffprobe failing, no video
stream with a size, an oversized report, or no answer within 60 seconds. On a
timeout or oversized report the script stops and reaps ffprobe before reporting
the error. Supply one input, optionally preceded by ``--display-size`` (exit status 2 for incorrect usage).
