Backup
======

How to backup the production database:
 * Use pg_dump or your preferred PostgreSQL backup tool
 * Store backups in a secure location

The media files on S3 are copied to the backup store every night with rclone, by the
Echoport target ``homepage-media``. ops-control's
``docs/HOMEPAGE_PYTHON_PODCAST_ECHOPORT.md`` describes the job and the restore. This
project has no command of its own for it.

Restore
=======

How to restore the production backup to the local database:
 * just production-db-to-local (see :doc:`install`; an existing local database is only
   replaced with ``--replace-existing`` and only after the complete dump loaded)

Repair and conversion recovery evidence
---------------------------------------

Portfolio conclusion migration 0011 now streams pages and handles each live/latest
record independently. Replaying that historical migration does not repair an
already-applied database; see ``portfolio_wagtail.rst`` before planning a repair.

For missing rendition repair, preserve stderr and distinguish unchanged failures
from committed replacements with cache purge pending. Retry only those cache IDs
with ``regenerate_broken_renditions --retry-cache-purge`` and the reported
``--database`` alias. See ``media_utils.rst``.
Cover import failures can retain uncertain storage names (including S3); inspect
references and object ownership before manual cleanup, as described in
``development.rst``. Never infer ownership solely from a prior exists check.

Weeknote conversion reports are atomically replaced from a unique sibling JSON
stage, with an append-only journal for recovery. If reporting fails after committed
revisions, preserve the retained ``.journal``, any ``.pending`` JSON stage and
stderr revision IDs before retrying. The old report describes the prior
run, not the partial new one; see ``weeknote_links.rst`` for recovery details.
