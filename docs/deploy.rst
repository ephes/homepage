Deploy
========

Staging and production deployments run through ops-control (SOPS-backed).

Ops-control Prerequisites
-------------------------

* An ops-control clone (set ``OPS_CONTROL`` if not located at
  ``/Users/jochen/projects/ops-control``, the justfile default)
* SOPS age key configured (``SOPS_AGE_KEY_FILE`` defaults to ``~/.config/sops/age/keys.txt``)
* ``PROJECTS_ROOT`` pointing at the parent directory that contains this repo
* ``just`` and ``uv`` installed locally

ops-control deploys homepage with pyinfra on both hosts (its
``services-metadata.yml`` names ``engine: pyinfra``; the site spec is
``pyinfra_support/homepage.py``). The Ansible playbook and its collection
bootstrap are gone; no second checkout besides ops-control is needed.

Deployment Commands
-------------------

From Justfile
~~~~~~~~~~~~~

Deploy to staging via ops-control::

    just deploy-staging

Deploy to production via ops-control::

    just deploy-production

The recipes call ``just deploy-one homepage staging`` or
``just deploy-one homepage production`` inside ``OPS_CONTROL``. This respects
ops-control's safety guards (deploy lock, protected-service checks); do not
bypass them by running pyinfra directly. Update ops-control before deploying.
``just pyinfra-check homepage <host>`` in ops-control shows the planned
changes without applying them.

``PROJECTS_ROOT`` defaults to this checkout's parent. The dispatcher always deploys
``$PROJECTS_ROOT/homepage``: name this checkout ``homepage`` when using that
default. A checkout named differently would select a sibling ``homepage`` instead;
set ``PROJECTS_ROOT`` explicitly to the parent of the intended ``homepage`` source
and verify it before deployment.
``SOPS_AGE_KEY_FILE`` is forwarded to the dispatcher.
These commands deploy the selected local source, including uncommitted changes;
inspect its status and diff before deployment.

Hosts and Site Names
--------------------

The SSH host name is not the site name. Check a deploy under the site name:

.. list-table::
   :header-rows: 1

   * - Host
     - SSH (``root@``)
     - Site
     - Portfolio
   * - staging
     - ``staging.wersdoerfer.de``
     - ``https://homepage.staging.django-cast.com``
     - ``https://design.staging.django-cast.com``
   * - production
     - ``wersdoerfer.de``
     - ``https://wersdoerfer.de``
     - ``https://design.wersdoerfer.de``

``staging.wersdoerfer.de`` serves no homepage: an old ``django_cast`` Traefik
route on staging answers it with 502. ``ALLOWED_HOSTS`` holds only the site
names and ``localhost`` (ops-control ``homepage_django_allowed_hosts``), so a
request with ``Host: staging.wersdoerfer.de``, or a curl to the app port
without its own ``Host`` header (curl then sends ``127.0.0.1:10013``), fails
with ``DisallowedHost`` and reaches Sentry as an error. A probe on the host
itself sets the site name and, as Traefik does, the forwarded protocol (else
Django answers with its HTTPS redirect)::

    curl -sS -o /dev/null -w '%{http_code}\n' \
        -H 'Host: homepage.staging.django-cast.com' \
        -H 'X-Forwarded-Proto: https' http://127.0.0.1:10013/

The first entry of ``DJANGO_ALLOWED_HOSTS`` must be the main site's full host
name, without a leading dot: production settings build
``WAGTAILADMIN_BASE_URL`` from it, the address in front of the links in
Wagtail's notification mails.

After a deploy, check the public pages with::

    just smoke staging      # or: just smoke production

It requests the front page, ``/blogs/ephes_blog/``, ``/jochen/``, ``/katharina/``,
``/cms/login/``, ``robots.txt`` and the portfolio front page under the site
names above and fails unless each answers 200.

Server Processes
----------------

On the servers, a parent process loads the site, calls a few pages once and then forks the
four gunicorn workers, which share that memory. ops-control lists the pages (``PRELOAD`` in
``pyinfra_support/homepage.py``); add one there when the site gets a new kind of page. What this means for the code:

* Whatever a module or a page opens before the fork must not be used by several processes. Database
  connections and other sockets are closed after the warm-up. A **thread** started while the site
  loads would exist only in the parent: start threads with the first request.
* New code needs a restart of the unit, which every deploy does. ``systemctl reload`` does not exist, and
  a ``SIGHUP`` restarts the whole site.
* During a restart visitors wait for a few seconds; they get no 502.
* The warm-up reports nothing to Sentry and sends no error mail. Its result is in the journal:
  ``journalctl -u homepage -g "warmed up"``.

Switching it off and the details: ops-control ``docs/HOMEPAGE_PYTHON_PODCAST_ECHOPORT.md``, "Preloading".

Scheduled Publishing
--------------------

``homepage-publish-scheduled.timer`` runs Wagtail's ``publish_scheduled`` every five
minutes on both hosts. It publishes posts at their "Go live" time and withdraws pages
at their expiry time. It pauses while a deploy is unfinished, also after one that
failed, until the next deploy succeeds.

Staging does not publish what was scheduled on production: every start of the site there
withdraws all approved go-live times. After a deploy to staging, schedule a test page
again. Details, checks and removal: ops-control
``docs/HOMEPAGE_PYTHON_PODCAST_ECHOPORT.md``, "Scheduled Publishing Timer".

Search Index
------------

Wagtail puts a page into the search index as soon as it is saved, and removes it when
it is deleted. A deploy does not rebuild the index; ``homepage-search-index.timer``
does that daily at 06:10 UTC on both hosts.

**When updating django-cast or Wagtail**, look in the release notes (django-cast:
"Upgrade actions") for ``update_index``. If they ask for it, start the timer's service
once on each host after the deploy, otherwise searches miss the new fields until the
next morning::

    ssh root@staging.wersdoerfer.de systemctl start homepage-search-index.service
    ssh root@wersdoerfer.de systemctl start homepage-search-index.service

The command returns when the rebuild is done and fails if the rebuild failed. Details:
ops-control ``docs/PYINFRA.md``, "Search index of the Wagtail sites".

Migration ``users.0004`` adds the PostgreSQL index that Wagtail's search needs and does
not create itself. Without it, every search reads the whole table of indexed pages. When
a Wagtail release brings its own index on ``title || body``, drop ours in a new migration.

Page Language
-------------

The site is English (``LANGUAGE_CODE = "en-us"``). ``PATH_LANGUAGES`` in ``config/settings/base.py`` names the
paths that are in another language: everything below ``/blogs/das_claas_und_nora_blog/`` is German, with
``<html lang="de">``, German buttons, dates and player texts and ``<language>de</language>`` in the feeds.
``homepage.core.language.path_language`` sets the language for the time of the request and takes it back afterwards;
the four web processes serve both languages. Nothing is stored in the database, the addresses and the IDs in the feeds
do not depend on it. Way back: remove the entry and deploy.

* When the slug of the blog changes, change the path here too.
* Answers from other addresses stay English, for example the messages after sending a comment.
* The Podlove player itself always uses the language of the browser.

Resume images
-------------

Uploaded resume images (profile, "no access" and signature images) are public.
django-resume stores new ones without the place where they were taken; of their
metadata only the orientation and the colour profile are kept.

If an image is replaced or removed in the resume editor, production deletes its
file once the change is saved and no resume names it any more
(``DJANGO_RESUME_DELETE_REPLACED_IMAGES`` in ``config.settings.production``).
Staging and local checkouts never delete: they use the same media bucket with a
copy of the production database, so they would delete files that production still
shows. The switch is on only if ``DJANGO_SENTRY_ENVIRONMENT`` is ``production``,
which ops-control sets for the production host. django-resume looks for uses in
every configured database and keeps the file if one cannot be reached, so
production settings have no ``legacy`` database unless ``LEGACY_DATABASE_URL`` is
set. Files that were left behind
earlier, and files with an older name than ``uploads/`` and 32 hexadecimal
digits, are not deleted. CloudFront can serve a deleted file until its cache
entry expires.

Post Photos on Staging
----------------------

"Post photos" of the CMS (``/cms/photos/``) makes a post of many photos from a phone. It is tried on staging first
(``CAST_POST_PHOTOS`` in ``config.settings.production``). The switch is on only if ``DJANGO_SENTRY_ENVIRONMENT`` is
``staging``, which ops-control sets for that host; without the variable it is off. What to know for a try:

* The nightly copy of the production database (02:20) replaces drafts and entries in the image library that were made on
  staging, and it brings the tables of production. ops-control runs the migrations of staging's version on the copy before
  the site starts again (``homepage-restore-scrub.service``). If they are missing nevertheless, ``just deploy-one homepage
  staging`` runs them.
* Photos go to the media bucket that production uses, too, under a name of their own. Deleting an image in the CMS
  removes its smaller versions; the uploaded file stays in the bucket (``DELETE_WAGTAIL_IMAGES``).
  Delete only photos that were uploaded on staging: the others come from production, which still shows
  the smaller versions that would go.
* Save drafts there. What is published on staging is public.

Database Backup
---------------

To backup the production database and restore it locally::

    just production-db-to-local

If the local ``homepage`` database already exists, the command refuses to run. Confirm
replacing it with ``just production-db-to-local homepage --replace-existing``, or pass
another name to restore into a separate database instead, e.g.
``just production-db-to-local homepage_prod``. The existing database is only replaced
after the complete dump loaded without errors; see :doc:`install` for the details and
for recovering from an interrupted restore.

**Important**: Make sure only PostgreSQL is running locally (not the full development stack)::

    just postgres

JSON Resume render themes
-------------------------

django-resume renders a resume with JSON Resume themes from a pinned catalog
(``/resume/<slug>/json-resume/themes/``). A theme is an npm package that the
``resumed`` renderer executes with Node.js; ``resumed`` 7 needs Node.js 24.

* ``DJANGO_RESUME_JSON_RESUME_THEME_DIR`` is the theme cache. It defaults to
  ``.django-resume-jsonresume-themes`` in the project root and can be set
  through the environment variable of the same name.
* Resume owners cannot make the server run ``npm install``
  (``DJANGO_RESUME_JSON_RESUME_ALLOW_CATALOG_THEME_INSTALL`` stays ``False``).
  **Preview render** and **Use render theme** work for themes in the cache and
  answer 403 with "... is not installed on this site ..." otherwise.
* Production: the ops-control deploy (``pyinfra_support/homepage.py``)
  installs Node.js 24 (NodeSource) and runs
  ``python manage.py install_json_resume_catalog_themes`` on every deploy,
  where ``homepage_resume_themes_enabled`` is set for the host. The command does
  nothing if the themes and the renderer are already there in the pinned versions;
  ``--force`` fetches all packages again, for example if files are damaged. The cache
  directory is excluded from the rsync, so it survives deploys. Staging has
  the switch off: themes answer 403 there.
* Locally, with Node.js 24 and npm on ``PATH``::

    uv run python manage.py install_json_resume_catalog_themes

2026-12-30 many photos in "Post photos" (staging)
-------------------------------------------------

A click on "Publish" or "Save as draft" got lost in Safari while photos were still uploading. The page now leaves the text of the
buttons alone.

Deployed on 2026-12-30 at 15:50 to staging with ``just deploy-one homepage staging``: ``5e52878``, before ``4ae99fc``. django-cast ``001b0e0f``
to ``d2da579f``, no migration. The conversion service stays on. The web server and the worker there now also run with
``MALLOC_MMAP_THRESHOLD_=131072``, which gives the memory of large photos back (ops-control,
``docs/HOMEPAGE_PYTHON_PODCAST_ECHOPORT.md``, "Memory of Photos"). Production was not touched.

Tried in a test VM with the settings of staging and 30 invented photos of 12 megapixels (JPEG and HEIC) in one post, on a phone screen:
in WebKit 26 of 34 mouse clicks arrived with the old version and all 132 with the new one, and all 20 taps, too. The three
posts that were checked had their 30 photos once and in the right order.

Verified on staging, without an upload: 144 page views in Chromium and WebKit on phone and desktop width, feeds with the same GUIDs, an episode plays in the five themes,
``/cms/photos/`` leads to the login, no errors in the journal, no new files in the media bucket, ``just smoke`` passes. All 368
requests during the deploy were answered with 200, the slowest after 8.7 seconds.
Rollback: deploy ``4ae99fc`` to staging; no database step.


2026-12-30 newest month first in the filter
-------------------------------------------

The filter by month begins with the newest month again in the Web Components theme, which had turned the list around once more
since django-cast sorts the months itself. In the Bootstrap 5 theme the search window does so, too, when it was opened on a list
of a single month. cast-webcomponents ``a1d48e50`` to ``b5476db3``, cast-bootstrap5 ``ec183350`` to ``8db43bf8``. No migration.

Deployed on 2026-12-30 with ``just deploy-one homepage <host>``:

* 11:49 to staging: ``4ae99fc`` of the main branch, with the conversion service.
* 11:52 to production: ``c7cbb98`` with nothing but the two themes changed (``pyproject.toml`` and ``uv.lock``), django-cast stays at
  ``c015611e``. The main branch was not deployed there. The commit is local (``65b11f0``): to build it again, check out ``c7cbb98``, set the
  revision of cast-webcomponents in ``pyproject.toml`` and run
  ``uv lock --upgrade-package cast-webcomponents --upgrade-package cast-bootstrap5``; ``uv.lock`` then has to name
  ``8db43bf8`` for cast-bootstrap5, not a later commit.

Verified on both hosts in Chromium and WebKit: order of the months in the five themes and in the search window, pages and feeds as
before with the same GUIDs, an episode plays, no errors in the journal, ``just smoke`` passes. All 680 requests during the two
deploys were answered with 200, the slowest after 8 seconds on staging and 4.2 on production.
Rollback: deploy ``c7cbb98`` to production, ``b58be8e`` to staging; no database step.


2026-12-30 production: the versions of 2026-12-29 together
----------------------------------------------------------

``c7cbb98`` brings everything that was tried on staging since ``ac2f401`` to production, see the entries below: django-cast
``6546bb1e`` to ``c015611e``, the five themes of ``41f80b4`` and the newsletter for the weeknotes only. Migrations ``cast.0108``
to ``cast.0112`` (help texts, two empty columns, two empty tables). "Post photos", the conversion of videos, Mediahelm and the
upload of audio to Voxhelm are off.

Deployed ``c7cbb98`` on 2026-12-30 at 11:30 to production with ``just deploy-one homepage production``, after python-podcast
and a fresh database backup (Echoport run 9761), which was read back completely. The later commit ``b58be8e`` was not deployed
there.
Verified on production: the four feeds have the same GUIDs as before; overview, post, page 2, search, a gallery and an episode
in the five themes at 390 and 1280 px in Chromium and WebKit, without script errors or sideways scrolling. An episode plays in
every theme; in the four themes with a bar it goes on after a link within the site. The form for the newsletter opens; nothing
was sent. No errors in the journal, ``just smoke`` passes. All 336 requests during the deploy were answered with 200, the
slowest after 4.5 seconds. The first view of a list took up to 6 seconds, because it made small covers: 8 new files in the media
bucket, two of them copies.
Known: in the Web Components theme the filter lists the oldest month first, since django-cast sorts the months itself. The
filter works. Repaired the same day, see above.
Rollback: deploy ``ac2f401``; no database step. The earlier version was tried on a local copy with ``cast.0112``: public pages,
feeds, and editing, publishing and deleting in the CMS. Do not migrate back while the newer version serves pages.


2026-12-29 repaired page "Post photos" (staging)
------------------------------------------------

``c7cbb98`` relocks django-cast from ``c8c78b98`` to ``c015611e``: "Post photos" publishes exactly what was confirmed, once, and
only for the account that began; text and photos survive a reload; photos from different time zones are in the right order.
Migration ``cast.0112`` adds an empty column. The page stays on for staging only, the conversion of videos and the upload of
audio to Voxhelm stay off.

Deployed ``c7cbb98`` on 2026-12-29 at 22:44 to staging with ``just deploy-one homepage staging``, after a dump of the
database. In production since 2026-12-30. Pages of the CMS that were open have to be loaded again.
Verified on staging: ``/cms/photos/`` leads to the login, its scripts are those that were tested; the feeds have the same GUIDs as
before; pages in the five themes at 390 and 1280 px in Chromium and WebKit without script errors or sideways scrolling, an
episode plays; no new files in the media bucket, no errors in the journal, ``just smoke`` passes. No request failed while the
site was deployed.
Verified with the same settings on a local copy at 393 px in Chromium and WebKit: five photos (JPEG and HEIC) become a draft,
also after a reload, and a published post, once, although the first answer was lost. Right after publishing, photos in HEIC are
grey until the worker has made their sizes, which took seconds.
Rollback: run ``manage.py migrate cast 0111`` with this version, then deploy ``3a1e523``. Without the migration the earlier version
works, too, but cannot delete old revisions of posts that were made with the page.


2026-12-29 "Post photos" of the CMS (staging)
---------------------------------------------

``3a1e523`` turns on the page "Post photos" on staging (``CAST_POST_PHOTOS``, "Post Photos on Staging" above). The packages
stay as they are; no migration. Production is not affected: the switch is off there.

Deployed ``3a1e523`` on 2026-12-29 at 21:52 to staging with ``just deploy-one homepage staging``, after a dump of the
database.
Verified on staging: ``/cms/photos/`` leads to the login, its scripts and styles answer 200, pages and feeds are as before,
no errors in the journal, ``just smoke`` passes. No request failed while the site was deployed. The proxy passes on requests
of 66 MB, and the host needs 11 seconds for an HEIC with 48 megapixels; the limit of a photo is 60 MB.
Verified with the same settings on a local copy, because the check had no login for staging: five photos (JPEG and HEIC)
become a draft at 393 px in Chromium and WebKit, and the draft and the photos can be deleted on the phone.
Rollback: deploy ``41f80b4``; no database step.


2026-12-29 fixes of django-cast and the five themes, small covers (staging)
---------------------------------------------------------------------------

``41f80b4`` takes django-cast ``c8c78b98``, django-indieweb ``b50f2334``, cast-bootstrap5 ``ec183350``, cast-react ``d2495bf9``,
cast-svelte ``78306dd5``, cast-vue ``dfb4539b`` and cast-webcomponents ``a1d48e50``, and has the newsletter for the weeknotes
only. Migrations ``cast.0108`` (help texts), ``cast.0109`` (one empty column), ``cast.0110`` and ``cast.0111`` (one empty table
each). The conversion of videos, the upload of audio to Voxhelm and the page "Post photos" stay off.

Deployed ``41f80b4`` on 2026-12-29 at 21:17 to staging with ``just deploy-one homepage staging``, after a dump of the
database. In production since 2026-12-30.
Lists and players show covers as WebP files of at most 512 pixels, and the first view of a page creates those that are
missing. Staging lacked 54 of 72, production has a database of its own and creates its own. The storage never replaces a
file: a name that is taken gets a suffix. The checks created 11 files with 437 KB; two of them are copies without a row,
because several requests asked for the same cover at once.
Verified on staging: the feeds have the same GUIDs as before; overview, post, page 2, search, a gallery and an episode in all
themes at 390 and 1280 px in Chromium and WebKit, without script errors or sideways scrolling. An episode plays in every
theme; in the four themes with a bar it goes on after a link within the site, and the title in the bar leads to the
episode. Lighthouse on phones gives 100 for performance, accessibility and best practices. The static files are those of the
packages, no errors in the journal, ``just smoke`` passes. No request failed while the site was deployed.
Rollback: deploy ``91e8d74`` with ``collectstatic --clear``. The migrations can stay while the page "Post photos" is off: the
column and the tables are empty.


2026-12-29 player bar of django-cast (staging)
----------------------------------------------

``91e8d74`` relocks django-cast from ``6546bb1e`` to ``e4180f3c``: fixes of its own player, which the pages of this site do
not use. No migration.

Deployed ``91e8d74`` on 2026-12-29 at 12:42 to staging, together with python-podcast ``9b96d80``. It was not deployed to
production on its own.
Rollback: deploy ``ac2f401`` with ``collectstatic --clear``; no database step.


2026-12-29 players after a broken connection, consent page on phones, readable code
-----------------------------------------------------------------------------------

``ac2f401`` takes django-cast ``6546bb1e``, cast-bootstrap5 ``b5713dd0``, cast-react ``68872abf``, cast-vue ``6b7a0947`` and
cast-webcomponents ``9b8879d5``, and has the consent page of IndieAuth for phones (``41baca6``). No migration.

Deployed ``ac2f401`` on 2026-12-29 to staging (10:49) and then production (10:54) with ``just deploy-one homepage <host>``,
production after a fresh database backup (Echoport run 9663).
Verified on both hosts: the feeds have the same GUIDs as before; overview, post, page 2, search, a gallery and an episode in
all themes at 390 and 1280 px in Chromium and WebKit, without script errors or sideways scrolling; every list of posts has a
page title; the static files are those of the packages; no errors in the journal; ``just smoke`` passes. No request failed
while the site was deployed. On staging the consent page fits at 390 and 320 px, and "Approve" and "Deny" lead back to an
invented app in both browsers. Lighthouse gives the post with code 100 for accessibility (96 before).
Rollback: deploy ``0e2da38`` with ``collectstatic --clear``; no database step.


2026-12-29 players, consent page of IndieAuth and long words
------------------------------------------------------------

``0e2da38`` takes django-cast ``66c36137``, django-indieweb ``66a579d4``, cast-bootstrap5 ``4b813727``, cast-vue ``b47e225b``, cast-react
``521d4ca5``, cast-svelte ``159f83b8`` and cast-webcomponents ``09bc058e``, and gives pages without a Wagtail page a title, so that the consent
page of IndieAuth opens again. No migration.

Deployed ``0e2da38`` on 2026-12-29 to staging (10:02) and then production (10:07) with ``just deploy-one homepage <host>``,
production after a fresh database backup (Echoport run 9648).
Verified on both hosts: the feeds have the same GUIDs as before; overview, post, page 2, search, a gallery and an episode in
all themes at 390 and 1280 px in Chromium and WebKit, without script errors or sideways scrolling; the static files are those
of the packages; no errors in the journal; ``just smoke`` passes. No request failed while the site was deployed. On staging
"Approve" and "Deny" of the consent page lead back to an invented app in both browsers. Its heading is wider than a phone.
Rollback: deploy ``df5ccbc`` with ``collectstatic --clear`` (see the entry below); no database step.


2026-12-29 gallery images at the post, author card, fixes of django-cast and three themes
-----------------------------------------------------------------------------------------

``df5ccbc`` relocks django-cast from ``6efc7edb`` to ``50a9fcaf``, cast-svelte to ``3dd8c54a``, cast-webcomponents to
``7f66d6ae`` and cast-vue to ``5c811161``, and has the author card, account pages and readability of ``a0c575f``.
Migration ``cast.0106`` adds ``Post.gallery_images`` and fills it from the old gallery table, ``cast.0107`` adds one empty
column.

Deployed ``df5ccbc`` on 2026-12-29 at 09:04 to production with ``just deploy-one homepage production``, after staging and a
fresh database backup (Echoport run 9643).
Verified on both hosts: 335 posts with 4504 pairs of post and image, the same pairs in the old table, the new one and the
texts; the same numbers of images and posts as before. 70 pages in all themes have the same pictures, the feeds the same
GUIDs and links (only the hidden author card differs). 71 static files answer 200, ``just smoke`` passes, no errors in the
journal. Galleries and the large view were looked at in the browser on staging, on production in the Vue theme. No request
failed while the site was deployed (98 pages and 196 static files on staging, 12 pages on production).
Rollback: with the new code run ``manage.py migrate cast 0105``, then deploy ``b9b45df``. Most pages answer 500 between the
two steps. ``collectstatic`` must run with ``--clear`` for that deploy: it keeps files that are newer than those of the
package, so the Vue theme would otherwise look for the scripts of the newer version and answer 500 (seen on staging).

2026-12-29 dependencies
-----------------------

``0dc7587`` updates dependencies in ``uv.lock``. django-cast stays at ``6efc7edb``. No migration.

Deployed ``0dc7587`` on 2026-12-29 at 07:49 to production with ``just deploy-one homepage production``, after staging.
Verified on both hosts: overview, a post, the feed and all themes answer as before, the page tree of the Wagtail sidebar and
the object store work, web and worker active with ``NRestarts=0``, no errors in the journal, ``just smoke`` passes.
Rollback: deploy ``ac3e450`` the same way; no database step.

2026-12-29 Micropub, Webmentions, /blogs/ and files cached for good
-------------------------------------------------------------------

``88d4156`` refuses Micropub replies, likes, reposts and bookmarks, keeps the input of the Micropub form when the login has
expired, replaces dead avatars, raises the limits for sent Webmentions, leads ``/blogs/`` to the front page and lets
browsers keep all built files of the themes for good (``CHANGELOG.md``). It also updates django-cast from ``4344b18b`` to
``6efc7edb``, which only removes the commands ``media_backup`` and ``media_restore``. No migration.

Deployed ``88d4156`` on 2026-12-29 at 07:18 to production with ``just deploy-one homepage production``, after staging.
Verified on both hosts: ``/blogs/`` leads to ``/``, a theme file with only the checksum of the build has ``immutable``, the dead
avatar below "Cheap Oracles" is a placeholder in Chrome and WebKit, the author links in the feed are absolute, the profile
page and the portrait are new, web and worker active with ``NRestarts=0``, no errors in the journal, ``just smoke`` passes.
The Micropub changes are covered by tests only.
Rollback: deploy ``5da7d90`` the same way; no database step.

2026-12-29 frozen resumes, input kept in the resume editor
----------------------------------------------------------

``5da7d90`` updates django-resume from ``66df5dd`` to ``2b4b2e2`` (with ``[pdf]``, which adds ReportLab) and django-indieweb
from ``7d5e999`` to ``849e57c``. Migration ``django_resume.0004`` adds one empty table.

Deployed ``5da7d90`` on 2026-12-29 at 07:09 to production with ``just deploy-one homepage production``, after staging. The
database backup of that night was there before.
Verified on both hosts: the commits of both packages, the migration, a Word and a PDF file of all three resumes in a
transaction that was rolled back, web and worker active with ``NRestarts=0``, no errors in the journal, ``just smoke`` passes.
Rollback: deploy ``81ebeb7`` the same way; the table can stay.

2026-12-29 heights of pictures, viewer and fields of the four themes
--------------------------------------------------------------------

``81ebeb7`` pins cast-vue ``90e6238b``, cast-react ``b5e692ee``, cast-svelte ``d2b337a3``, cast-webcomponents ``39f02a06``,
cast-bootstrap5 ``83fa8d36`` and django-cast ``4344b18b``. Pictures have their real height in the HTML, so that the text no
longer moves when they load; the picture viewer fits the window; the filters work in Safari; light pictures on phones come
from the site itself. No migration.

Deployed ``81ebeb7`` on 2026-12-29 at 06:48 to production with ``just deploy-one homepage production``, after staging. With it the
home of the site got mode ``0750`` (``docs/FILE_ACCESS.md`` in ops-control).
Verified on production: pages, pictures, audio with ranges, static files and feeds; the four themes in WebKit, and in Firefox
on staging; ``just smoke`` passes, no errors in the journal, and the default view is the same as before, except that long
headings wrap on phones.
Lighthouse on phones, 85 posts of both sites on production: performance 100 on all of them with React and Svelte, on 84 with
Web Components and on 83 with Vue. The others have 98 or 99 because of one large picture at the top. Accessibility is 100
everywhere. Two posts with embedded foreign content have 92 and 96 for best practices.
Rollback: deploy ``762980c`` the same way; no database step.

2026-12-29 late fonts in the Web Components theme
-------------------------------------------------

``762980c`` updates cast-webcomponents from ``503d2773`` to ``606aabcc``: a font that arrives after the page is painted is used
from the next page on, so that it no longer moves the page. No migration.

Deployed ``762980c`` on 2026-12-29 to staging and then production with ``just deploy-one homepage <host>``.
Verified on both hosts: on a slow phone in Chrome the list of episodes no longer shifts (0.12 before, now 0), ``just smoke``
passes, no errors in the journal, and the default view is the same as before.
Rollback: deploy ``943708a`` the same way; no database step.

2026-12-28 corrections to the four themes in the evening
--------------------------------------------------------

``943708a`` pins cast-vue ``20552d19``, cast-react ``44753e9d`` and cast-webcomponents ``503d2773``: lighter pictures on
phones, the real size of covers in the Vue theme, no page wider than the window in WebKit for lists with galleries in the
Web Components theme, and sound that goes on in the React theme. No migration.

Deployed on 2026-12-28 to staging and then production with ``just deploy-one homepage <host>`` in steps: ``0ea76a9``,
``c91cc8f``, ``943708a``. Verified on both hosts: the themes in WebKit, Firefox and Chrome, ``just smoke`` passes, no
errors in the journal, and the default view is the same as before.
Lighthouse on production (median of three, phone and desktop): the four themes have 100 on every kind of page, apart
from performance 99 on phones for the post with a hundred pictures (all but Svelte), and SEO where a page is ``noindex``.
Rollback: deploy ``c2d76dc`` the same way; no database step.

2026-12-28 German wording of the Web Components theme
-----------------------------------------------------

``4e1f7f8`` updates cast-webcomponents from ``dc8cdcad`` to ``3d691d02``: its German texts have a context of their own and
no longer mix with those of other packages. Above posts on a German blog the theme now says "Beitrag" instead of "Abschicken". No migration.

Deployed ``4e1f7f8`` on 2026-12-28 to staging and then production with ``just deploy-one homepage <host>``.
Verified on both hosts: the labels of all themes, and the default view is the same as before; on staging, the theme in
WebKit and Firefox. Web and worker are active with ``NRestarts=0`` and ``just smoke`` passes.
Rollback: deploy ``698b064`` the same way; no database step.

2026-12-28 four themes: React and Vue redesigned, Svelte and Web Components new
-------------------------------------------------------------------------------

``698b064`` pins cast-vue ``4e18972e``, cast-react ``4a49d7c``, cast-svelte ``03fc5191`` and cast-webcomponents ``dc8cdcad``.
Svelte and Web Components are new in the theme menu. The default theme stays the same. No migration.

Deployed ``698b064`` on 2026-12-28 to staging and then production with ``just deploy-one homepage <host>``.
Verified on staging and then on production in WebKit and Firefox (Playwright), phone and desktop: player, chapters,
transcript that follows the sound, search, theme menu, dark mode, gallery, and sound that goes on between pages.
Safari itself was not used. Screenshots of the default view before and after are the same. Web and worker are active with ``NRestarts=0``,
no errors in the journal, and ``just smoke`` passes.
Rollback: deploy ``97a876f`` the same way; no database step. Visitors who chose Svelte or Web Components then get
the default theme.

2026-12-28 image sizes of drafts in the background, django-cast 9b453a27
------------------------------------------------------------------------

``97a876f`` updates django-cast from ``ae59a3fc`` to ``9b453a27``. Saving a draft queues the missing sizes of its
images for ``homepage-db-worker``. The preview opens at once with placeholders and shows each photo when it is
ready; a photo whose file cannot be read is marked. No migration.

Deployed ``97a876f`` on 2026-12-28 to staging and then production with ``just deploy-one homepage <host>``.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the new script is in the static files and
``just smoke`` passes. On staging, with the two builds of django-cast before this one: the preview of a draft with
30 new photos of 6.7 MB loaded in 0.4 s and was complete after about 4 minutes without a reload; a post
published while the worker was busy showed the originals until its sizes were ready; a missing original was
marked. The final build was then tried on staging with 18 photos in all five themes: every preview loaded within
0.6 s and completed without a reload, a post published in the editor meanwhile showed the originals and then its
sizes. Known limit: a photo opened large while its size is missing stays grey until it is opened again.
Rollback: deploy ``601f55b`` the same way; no database step. Every way back from ``97a876f`` or later to a version
before ``97a876f`` also has to look at the queue, besides the steps in the newer entries above: the older worker does
not know the task ``cast.rendition_tasks.create_draft_renditions`` and marks each one still in the queue as failed. So
leave drafts and their previews alone for a moment, let the running worker finish, and deploy when this prints 0::

    cd /home/homepage/site && sudo -u homepage .venv/bin/python manage.py shell \
        --settings=config.settings.production -c "from django_tasks_db.models import DBTaskResult; \
        print(DBTaskResult.objects.filter(task_path='cast.rendition_tasks.create_draft_renditions', \
        status__in=['READY', 'RUNNING']).count())"

Staging has the same settings. Leave the other tasks in the queue alone; transcripts, mails and webmentions are among
them. If it cannot wait, deploy at once: the drafts are safe, the failed tasks stay in the list of results, and the older
version makes the missing sizes itself when somebody opens the preview.

2026-12-28 menu entry "Newsletter", scheduled date of posts, django-cast ae59a3fc
---------------------------------------------------------------------------------

``57073a5`` updates django-cast from ``b23122dd`` to ``ae59a3fc``. The menu entry for the newsletter subscribers
is called "Newsletter" and is no longer cut off. A new post that goes live on schedule shows the scheduled
date. Migration ``cast.0105`` adds the empty column ``Post.automatic_visible_date`` and changes no data.

Deployed ``57073a5`` on 2026-12-28 to staging and then production with ``just deploy-one
homepage <host>``.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the timers are active, ``cast.0105`` is
applied and ``just smoke`` passes; the feed and its newest entry answer 200. On staging, the menu entry is
readable in a browser in German and English, at desktop and phone width.
Rollback: deploy ``e179b68`` the same way; the column can stay, no database step.

2026-12-27 no reported inline scripts, videos load on play
----------------------------------------------------------

``219f5aa`` moves the scripts of the blog list and the posts to static files, allows the two early color mode
scripts by their hash (``docs/csp.rst``) and underlines the links in the newsletter form and in webmentions.
It updates cast-bootstrap5 from ``57bd1ec0`` to ``1348a878`` and django-cast from ``59a4c3e5`` to
``b23122dd``, where a video with a poster loads only when it is played. No migration.

Deployed ``219f5aa`` on 2026-12-27 to staging and then production with ``just deploy-one homepage
<host>``.
Verified on both hosts: ``just smoke`` passes. In a browser, 13 pages report no violation of the policy; the
search for "python" does, because it lists the old post with the embedded notebook. The color mode is set
before the first frame and the switch keeps its value after a reload. The video in the blog list sends no
request before it is started, and plays. Copying the link and sharing to Mastodon work. Lighthouse 13.9.1
on production: Accessibility and Best Practices are 100 on the blog list and on a post, mobile and desktop.
Rollback: deploy ``2f785be`` the same way; no database step.

2026-12-27 one blog in German, no link secrets in the log, sqlparse 0.6.1
-------------------------------------------------------------------------

``2f785be`` declares the pages and feeds of "Claas und Nora sagen Hallo" as German (`Page Language`_), logs
the URL pattern instead of the path (`Logging`_) and updates sqlparse to 0.6.1 (CVE-2026-112307) and
django-cast from ``00c5075d`` to ``59a4c3e5``. No migration.

Deployed ``2f785be`` on 2026-12-27 to staging and then production with ``just deploy-one homepage
<host>``.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the timers are active and ``just
smoke`` passes. 87 addresses of the blog are in German, with the same addresses, feed GUIDs and dates; 158
other addresses answer as before. German and English pages asked for in turn keep their language. An
episode plays. A made-up newsletter link and an unknown address left no path in the journal.
Rollback: deploy ``de31632`` the same way; no database step. To take back only the language, remove the
entry in ``PATH_LANGUAGES``.

2026-12-24 player texts follow the page language, django-cast 00c5075d
----------------------------------------------------------------------

``9a90a46`` and ``de31632`` update django-cast from ``fef9b2ee`` to ``00c5075d``: the texts around the player
follow the language of the page. All pages of this site declare ``en-us``, so nothing changes for visitors.
No migration.

Deployed ``de31632`` on 2026-12-24 to staging and then production with ``just deploy-one homepage
<host>``. No open database tasks before the production restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the four processes are warmed up,
scheduled publishing runs, the page cache answers and ``just smoke`` passes. 320 public addresses answer
as before, apart from the names of the player scripts.
Rollback: deploy ``2477620`` the same way; no database step.

2026-12-24 no dead feeds in the default cache, django-cast fef9b2ee
-------------------------------------------------------------------

``3deebdf`` updates django-cast from ``8246f84a`` to ``fef9b2ee``: django-cast respects the switched-off
feed cache of this site and no longer writes every built feed to the default cache. Migration
``cast.0104`` changes labels only and runs no SQL.

Deployed ``3deebdf`` on 2026-12-24 to staging and then production with ``just deploy-one homepage
<host>``. No open database tasks before the production restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the four processes are warmed up,
scheduled publishing runs, the pages for guests are the same from memory and past it, and ``just
smoke`` passes. 71 public pages answer as before, and both feeds with all their headers, compressed and
as ``304``. Requests for the feeds left no new file in the cache directory.
On production, 267 files with 23 MB of old feeds are still there. Django removes some when the cache
reaches 10,000 entries; it holds 4,871.
Rollback: deploy ``9a06779`` the same way; no database step.

2026-12-23 one loaded site for four processes
---------------------------------------------

The four web processes are now forked from one that has loaded the site (`Server Processes`_). The
change is in ops-deploy and ops-control; ``a01a19c`` only describes it.

Deployed ``a01a19c`` with ops-deploy ``d38e0420`` on 2026-12-23 to staging and then production
with ``just deploy-one homepage <host>``. No open database tasks before the production restart.
Verified on both hosts: the parent has no connection open, every worker its own to PostgreSQL, web and
worker are active with ``NRestarts=0``, scheduled publishing runs and ``just smoke`` passes. 71 public addresses on
production answer as before. On staging, the checks of the guest pages pass, a killed
worker is replaced at once, and a restart answered every request: the longest wait was 5.2 s,
where the site used to answer 502 for 2.7 s.
Memory of the site on staging: 581 MB before and 269 MB now after a start, 659 and 429 to
436 MB after 128 requests for eight kinds of pages. Response times are unchanged.
Rollback: ``app.preload`` empty in ops-control (its
``docs/HOMEPAGE_PYTHON_PODCAST_ECHOPORT.md``, "Preloading"), then deploy; no database step.

2026-12-23 image sizes in the background, django-cast 8246f84a
--------------------------------------------------------------

``6abe485`` updates django-cast from ``0c4eb56c`` to ``8246f84a``: ``homepage-db-worker``
creates the image sizes of a published post, no longer the request. It also brings the
timeouts for S3 and Mailgun (`Timeouts of S3 and Mailgun`_). No migration.

Deployed ``6abe485`` on 2026-12-23 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the journal holds
no error since the start, and 20 public addresses (start page, lists, filter, search,
posts, all feeds, login page) answer as before. On staging, publishing a post with ten
photos of 12 megapixels in the editor took 0.4 instead of 58 s and held no transaction
longer than 0.3 s (51 s before); all sizes were there after 61 s. Until then the page
showed the originals. An image whose task was lost got its sizes after the next
view of the page. A file of 150 MB went to S3 within the new timeouts.
Rollback: deploy ``851b6c5`` the same way; no database step. Queued tasks run with the old
version, too.

2026-12-23 pages for guests from memory
---------------------------------------

``851b6c5`` gives visitors without a login finished pages and feeds from the memory of the
web processes (:doc:`guest_pages`). ``migrate`` creates triggers on the content tables; there
is no migration.

Deployed ``851b6c5`` on 2026-12-23 to staging and then production with ``just
deploy-one homepage <host>``.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the journal holds
no error since the start and ``just smoke`` passes. On production,
116 public addresses of the site and the portfolio are the same from the cache and past it,
except for tokens.
On staging, changed titles, a draft, its preview, a moderated comment, a protected and an
unpublished post and lost database connections showed at once in all four processes.
Measured locally with production settings and four processes: a list took 0.8 instead of 28 ms
of computing time and the site answered 2,570 instead of 126 requests per second.
Rollback: ``DJANGO_GUESTCACHE=False`` (:doc:`guest_pages`, "Switch it off"). ``ca432ff`` is the last version
without the cache; it runs with the triggers.

2026-12-23 leaner pages and feeds, django-cast 0c4eb56c
-------------------------------------------------------

``41fac95`` updates django-cast from ``85a6b035`` to ``0c4eb56c``: blog lists, posts and
feeds need fewer queries, and images in lists and feeds carry their description as
alternative text. No migration.

Deployed ``41fac95`` on 2026-12-23 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production restart.
Verified on both hosts: the lock file names ``0c4eb56c``, web and worker are active with
``NRestarts=0`` and the journal holds no error since the start. Of 54 public addresses
(start page, lists, filters, search, all themes, 25 posts, all feeds, login page), 49 are
unchanged except for tokens; the other five show one image that now has its alternative
text. On staging, the preview of posts and lists and the editor worked.
Rollback: deploy ``f742d16`` the same way; no database step.

2026-12-23 prepared database queries and the search index
---------------------------------------------------------

``28e2507`` prepares database queries (:ref:`database-connections`) and adds the index
for the search with migration ``users.0004`` (`Search Index`_).

Deployed ``750fef7`` (the same code) on 2026-12-23 to staging and then production with
``just deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the index is valid and used, web and worker started after the
migration and are active with ``NRestarts=0``, the journal holds no error since the
start and ``just smoke`` passes. Fifteen public pages, feeds, the search, a filter and
the login page are unchanged except for tokens. The site still holds five PostgreSQL
connections (production 18 of 100 in total) with 2 to 6 MB of memory each.
Measured on staging, before and after in turns in one process: a post 53 and 46 ms, the
blog index 74 and 68 ms, a tag filter 67 and 55 ms, a search 175 and 92 ms. The index
alone would bring the search to 68 ms: PostgreSQL reuses a general plan for the prepared
search, which does not know the search term. Two of 27,000 requests in two days were
searches, so the other pages decide.
Rollback: deploy ``c22aa23`` the same way; the index can stay.

2026-12-23 addresses with umlauts, django-cast 85a6b035
-------------------------------------------------------

``c22aa23`` updates django-cast from ``2114a898`` to ``85a6b035``: a blog may
have umlauts in its address. Posts with umlauts worked before.
Migration ``cast.0103`` adds the empty column ``Episode.external_guid``.

Deployed ``c22aa23`` on 2026-12-23 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production restart.
Verified on both hosts: the venv names ``85a6b035``, web and worker are active with
``NRestarts=0``, the journal holds no warning since the start and ``just smoke``
passes. On staging, a blog and a post with umlauts (removed again) answered
200 over HTTPS, as did the blog's feed page and both feeds; before the deploy its
pages were server errors and its feeds were not found.
The start page, blog lists, all feeds and the 17 blog posts whose address already had
umlauts have the same content as before on both hosts, apart from form tokens.
Rollback: deploy ``0568a0c`` the same way; no database step, the previous version runs
with the new column.

2026-12-23 home pages with images, django-cast 2114a898
-------------------------------------------------------

``336731b`` updates django-cast from ``0f93fcb2`` to ``2114a898``: a ``cast.HomePage``
no longer answers with a server error, with or without images. No migration. This site
has no such page yet.

Deployed ``336731b`` on 2026-12-23 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production restart.
Verified on both hosts: the venv names ``2114a898``, web and worker are active with
``NRestarts=0``, the journal holds no warning since the start and ``just smoke``
passes. On staging, three home pages (text, image, gallery) created in a transaction
that was rolled back answered 500 before and 200 after the deploy. On production, the
blog overview and five posts have the same HTML as before.
Rollback: deploy ``dfde19a`` the same way; no database step.

2026-12-23 imprint and privacy policy in the browser's language
---------------------------------------------------------------

``66542b8`` serves ``/impressum/`` and ``/datenschutz/`` in German or English by
``Accept-Language`` (:doc:`legal`) and drops § 5 DDG from the imprint. No migration.

Deployed ``66542b8`` on 2026-12-23 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production restart.
Verified on both hosts: both pages answer in German for a German browser, in English
for an English or French one and without the header, with ``Vary: Accept-Language``;
the start page, the blog overview and the pages of the portfolio host have the same HTML
as before for a German browser. Web and worker are active with ``NRestarts=0``, the
journal holds no error since the start and ``just smoke`` passes.
Rollback: deploy ``e78c64c`` the same way; no database step.

2026-12-23 django-cast 0f93fcb2 and django-resume 66df5dd
---------------------------------------------------------

``6f1e78d`` updates django-cast from ``47a0b010`` to ``0f93fcb2``: transcript pages
read only the file they show, and podcast feeds offer transparent artwork. This site
has neither transcripts nor podcast artwork. Migration ``cast.0101`` adds a column,
``cast.0102`` found nothing to copy. The deploy also brought ``019110f``
(django-resume ``66df5dd``).

Deployed ``6f1e78d`` on 2026-12-23 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production restart.
Verified on both hosts: the venv names ``0f93fcb2``, both migrations are applied, web
and worker are active with ``NRestarts=0``, the journal holds no error since the start
and ``just smoke`` passes.
django-resume ``66df5dd`` no longer reinstalls the JSON Resume themes if they are already
there in the pinned versions (`JSON Resume render themes`_). On production, that step
took 1.9 s; the 37 deploys of the day before needed 15 s in the median and up to 35 s.
The theme cache is still the one installed on 2026-12-22.
Rollback: deploy ``418b16b`` the same way; no database step. That version runs on the
new schema but cannot create iTunes artwork there.

2026-12-22 imprint and privacy policy on production
---------------------------------------------------

``34935ed`` switches ``/impressum/`` and ``/datenschutz/`` on for production too, with the
right postal address and email (:doc:`legal`). ``c153df6`` filters the user ID of password
reset links in error mails. No migration.

Deployed ``c153df6`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production restart.
Verified on both hosts: both pages answer 200 with the new address and email in German
and English, the footer of all five themes links them, the pages of the portfolio host
have the same HTML as before, web and worker are active with ``NRestarts=0``, the
journal holds no error since the start and ``just smoke`` passes. The newsletter is off
and its signup page answers 404.
Rollback: deploy ``3956442`` the same way; no database step.

2026-12-22 error mails without personal data
--------------------------------------------

``53a171b`` replaces Django's handler for the error mails to the admins
(:ref:`error-mails`) and adapts the privacy policy, which stays off on production. No
migration.

Deployed ``53a171b`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. Verified on both hosts: the ``django`` logger has only
the new handler, web and worker are active with ``NRestarts=0``, the journal holds no
error since the start and ``just smoke`` passes. On staging, a sample error with an
address, cookies, credentials and form data in a shell with the in-memory mail backend
gave a mail with none of them; nothing was sent. On production, no error was
provoked, and the imprint and the privacy policy still answer 404.
Rollback: deploy ``eb5cf5c`` the same way; no database step.

2026-12-22 django-resume 597173d
--------------------------------

``eb5cf5c`` updates django-resume from ``16eeeb0`` to ``597173d``: an imported list
entry whose ID holds a slash is refused with a message, and a stored one no longer
breaks the editing view and the admin page. No migration.

Deployed ``eb5cf5c`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production restart.
Verified on both hosts: the venv names ``597173d``, web and worker are active with
``NRestarts=0``, the journal holds no error since the start and ``just smoke``
passes. On staging, in a transaction that was rolled back, a synthetic entry with
such an ID opened inline and in the admin and could be deleted, and the import
refused it. On both hosts the stored resumes are unchanged and their public pages
show the same text as before; on production the imprint, the privacy policy and the
newsletter signup still answer 404.
Rollback: deploy ``7133508`` the same way; no database step.

2026-12-22 weeknotes newsletter, switched off
---------------------------------------------

``09893bd`` prepares the newsletter for the weeknotes (:doc:`newsletter`): own texts, the
signup form below the weeknotes and links on the start page and in every footer. All of
it shows only while the newsletter is on, and it is off on both hosts. No migration.

Deployed ``09893bd`` on 2026-12-22 to staging and then production with ``just deploy-one
homepage <host>``. Verified on both hosts: web and worker are active with
``NRestarts=0``, the journal holds no error since the start, ``just smoke`` passes and
the signup page answers 404. On production, the start page, the profile pages, a 404 page
and the blog overview, weeknotes and an article in all five themes have the same HTML as
before except for the name of the stylesheet; the imprint and the privacy policy still
answer 404.
Rollback: deploy ``b6f1bc7`` the same way; no database step.

2026-12-22 imprint and privacy policy, staging only
---------------------------------------------------

``b633e41`` adds ``/impressum/`` and ``/datenschutz/`` to the main site with links
in the footer (:doc:`legal`). They are on for staging only, until the owner has
approved the texts; a production deploy of this commit shows neither pages nor
links. No migration.

Deployed ``b633e41`` on 2026-12-22 to staging only with ``just deploy-one homepage
staging``. Verified: web and worker are active with ``NRestarts=0``, the journal
holds no error since the start, ``just smoke staging`` passes, both pages and the
footer links are there, the newsletter is off, and the portfolio host is unchanged.
Rollback: deploy ``2881eab`` the same way; no database step.

2026-12-22 django-cast 47a0b010
-------------------------------

``3e97cb8`` updates django-cast from ``1ac189dc`` to ``47a0b010``. Quotes and
lists sent to the editor API as Markdown keep their form; ``> Text`` was stored as
an empty quote and an ordinary paragraph. Micropub uses the same
code and splits a quote around a list, heading, rule or quote inside it. No migration.

Deployed ``3e97cb8`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``47a0b010``, web and worker are active with
``NRestarts=0``, the journal holds no error since the start, ``just smoke`` passes
and the newsletter is off. In a shell on both hosts, Markdown with quotes and lists
kept its form through the API's conversion and back. On staging, a post created from
Markdown through the API and sent back with ``PATCH`` stayed the same, in a
transaction that was rolled back.
Rollback: deploy ``0c425f1`` the same way; no database step.

2026-12-22 django-cast 1ac189dc
-------------------------------

``c394d72`` updates django-cast from ``72097853`` to ``1ac189dc``. The
editor API no longer removes pictures, iframes, tables, code, anchors or the quote
around a paragraph when a client sends back a post it read; it shows such a
paragraph as a placeholder that keeps it unchanged. No migration.

Deployed ``c394d72`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production restart.
Verified on both hosts: the venv names ``1ac189dc``, web and worker are active with
``NRestarts=0``, the journal holds no error since the start, ``just smoke`` passes
and the newsletter is off. In a read-only transaction, the text blocks of all posts
were converted to the API form and back without a loss; 18 of 1755 are
placeholders. On staging, a ``PATCH`` of each of the 16 posts with such text kept
it, in a transaction that was rolled back.
Rollback: deploy ``5d54102`` the same way; no database step.

2026-12-22 django-cast 72097853
-------------------------------

``74efe68`` updates django-cast from ``7efb967b`` to ``72097853``: the newsletter
can mail the whole post, stores the wording shown at signup and confirmation, and
asks for a voluntary reason after the confirmation (:doc:`newsletter`). The
newsletter stays off. Migration ``cast.0100`` adds columns with database defaults.

Deployed ``74efe68`` on 2026-12-22 to staging and then ``5e30983`` (only a deploy
record on top) to production with ``just deploy-one homepage <host>``. No open
database tasks before the production restart.
Verified on both hosts: the venv names ``72097853``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes. ``cast.0100`` is applied, the newsletter is off with the content
"teaser", there are no subscribers and the signup page answers 404. On staging, in
a read-only transaction and without sending, the mails of the six latest weeknotes
were built with the whole post: 4 to 10 KB of HTML, all links absolute. Two were
viewed at 900 and 375 pixels and had no horizontal scrolling.
Rollback: deploy ``9f27335`` the same way; no database step, the new columns can
stay.

2026-12-22 Micropub quotes, lists and code keep their form
----------------------------------------------------------

``9f27335`` stores the HTML of new Micropub posts so that saving in the CMS keeps
quotes, lists and code without a language (:doc:`indieweb`). Stored posts are not
changed. No migration.

Deployed ``9f27335`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the
journal holds no error since the start and ``just smoke`` passes. On both hosts
a quote and a list with paragraphs, a list item without a list and code without
a language came out of the converter in the new form, and the text field of the
CMS returned the quote and the lists unchanged; nothing was stored.
Rollback: deploy ``f2fa907`` the same way; no database step.

2026-12-22 django-resume 16eeeb0
--------------------------------

``f2fa907`` updates django-resume from ``f25a9ba`` to ``16eeeb0``: replacing the
token of an expired CV link gives the new link its full lifetime. No migration.

Deployed ``f2fa907`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``16eeeb0``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes. On staging, in a transaction that was rolled back, a synthetic
expired link stayed refused after renaming its receiver, and the link of a new
token opened the CV. On production the stored resumes are unchanged and their
public pages show the same text as before.
Rollback: deploy ``e51d2e7`` the same way; no database step.

2026-12-22 django-cast 7efb967b
-------------------------------

``01529c5`` updates django-cast from ``4c74bafa`` to ``7efb967b``: after a
contributor is renamed, transcripts of old episodes show the new name instead of
none. No migration.

Deployed ``01529c5`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``7efb967b``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes.
The site has no transcripts, so ``assign_transcript_speakers`` had nothing to do.
Rollback: deploy ``bd0eebd`` the same way; no database step.

2026-12-22 Pictures in the text open in the CMS
-----------------------------------------------

``3675104`` lets the CMS open posts with a picture inside the text and keep it when
saving (:doc:`indieweb`). They failed with a server error, and old imported posts
lost such pictures. Stored posts are not changed. No migration.

Deployed ``3675104`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the
journal holds no warning and ``just smoke`` passes. On staging, in a transaction
that was rolled back, texts with a picture from another site, a GIF and a picture
in a link and in a list opened and were saved unchanged, and an old imported post
kept its two pictures. On production a read-only conversion of the only stored
post with such pictures kept both.
Rollback: deploy ``11f2ede`` the same way; no database step. The old code again
fails to open such posts, or drops their pictures when saving old imported ones.

2026-12-22 django-cast 4c74bafa
-------------------------------

``11f2ede`` updates django-cast from ``b8768ec5`` to ``4c74bafa``: when the file of
an audio is replaced, approved voice samples that are a time range of it go back
to pending and need a new approval before they are used for speaker recognition
again. No migration.

Deployed ``11f2ede`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``4c74bafa``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes. On staging, in a transaction that was rolled back, changing the
file of an audio set an approved sample to pending; changing the title did not.
Rollback: deploy ``34972d0`` the same way; no database step.

2026-12-22 django-resume f25a9ba
--------------------------------

``34972d0`` updates django-resume from ``64311f3`` to ``f25a9ba``: resumes show
text in angle brackets as escaped text instead of dropping it, and the
``headwind`` theme shows visitors no placeholders. No migration.

Deployed ``34972d0`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``f25a9ba``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes. On staging, in a transaction that was rolled back, a synthetic
``headwind`` resume showed ``List<String>`` as text and no placeholder, and its
timeline form had the badge editor. On production the public resume pages show the
same text as before; no stored resume uses ``headwind`` or angle brackets.
Rollback: deploy ``9825c42`` the same way; no database step.

2026-12-22 Micropub photos as Wagtail images
--------------------------------------------

``644daf5`` stores uploaded Micropub photos as Wagtail images in image blocks, so
the CMS opens such a post and keeps the photo when it is saved (:doc:`indieweb`).
Existing posts are not changed. No migration.

Deployed ``644daf5`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the
journal holds no warning and ``just smoke`` passes. On staging a test photo with a
GPS position went through the media endpoint into a draft: the image had no
position, the editor opened and saved the draft with the photo still in it, and
the draft view showed it with its alternative text and sizes. The test data was
deleted. On production the installed files match the commit and an upload address
is recognised; no test post was made there.
Rollback: deploy ``5f06c59`` the same way; no database step. Posts made in the
meantime keep their image blocks, which the old code shows too.

2026-12-22 django-cast b8768ec5
-------------------------------

``180f1e2`` updates django-cast from ``c5bda186`` to ``b8768ec5``: the audio, video
and transcript choosers open for users who may choose but not add media. They
failed with a server error. No migration.

Deployed ``180f1e2`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``b8768ec5``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes. On staging, in a transaction that was rolled back, a user with
only the choose permission got each chooser without the upload tab and could pick
audio and video, and the
upload was still refused.
Rollback: deploy ``2a3ebb1`` the same way; no database step.

2026-12-22 django-resume 64311f3
--------------------------------

``9ad951a`` updates django-resume from ``cee6f18`` to ``64311f3``: JSON Resume
exports no longer contain the CV access tokens, imports drop them, and the cover
letter in the ``headwind`` theme shows its first section. No migration.

Deployed ``9ad951a`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``64311f3``, web and worker are active
with ``NRestarts=0``, the journal holds no warning since the start and ``just
smoke`` passes. The stored resumes are unchanged, none of their tokens is in an
export, and the public cover letters show the same text on production. On
staging, in a transaction that was rolled back, the link of a synthetic resume
opened the original but not its imported copy, and all three themes showed every
cover letter section once.
Rollback: deploy ``5bb3116`` the same way; no database step.

2026-12-22 django-cast c5bda186
-------------------------------

``f69c797`` updates django-cast from ``2d6cd96f`` to ``c5bda186``: deleting a
user account keeps its audio and video, and a withdrawn speaker name leaves the
published transcript. Migration ``cast.0099`` drops ``NOT NULL`` from the user of audio and video and changes no
rows.

Deployed ``f69c797`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``, after a production database backup. No open database
tasks before the production restart.
Verified on both hosts: the venv names ``c5bda186``, ``cast.0099`` is applied,
web and worker are active with ``NRestarts=0``, the journal holds no error and
``just smoke`` passes. On staging, in a transaction that was rolled back, a
withdrawn name left the transcript files, and audio, video and transcript of a
deleted account stayed. This site has no transcripts.
Rollback: deploy ``598a64b`` the same way and leave the migration in place; the old
code runs with it. Give audio and video without a user one again first, since
the old admin fails on them (none on 2026-12-22).

2026-12-22 django-resume cee6f18
--------------------------------

``16e97ec`` updates django-resume from ``ec27001`` to ``cee6f18``: new resume
images are stored without the place where they were taken, and production deletes
the file of a replaced or removed image (see "Resume images"). ``24e7daa`` drops
the ``legacy`` database from the production settings. No migration.

Deployed ``16e97ec`` and then ``24e7daa`` on 2026-12-22, each to staging and then
production with ``just deploy-one homepage <host>``. After the first deploy the
check for other uses failed on production, because the settings named a
``legacy`` database that does not exist there. The file was kept, and
``24e7daa`` fixes it.
Verified on both hosts: the venv names ``cee6f18``, web and worker are active
with ``NRestarts=0``, the journal holds no warning since the start and ``just
smoke`` passes. The public resume pages answer as before. A synthetic photo
stored through the cover form kept its orientation and lost its GPS position.
Production deleted that file, staging kept it until the check removed it. The
files that were stored before are all still there.
Rollback: deploy ``c0201d0`` the same way; no database step.

2026-12-22 django-resume ec27001
--------------------------------

``e3dfd72`` updates django-resume from ``2511c61`` to ``ec27001``. The inline
endpoints for a single CV token return a form instead of HTTP 500; no page
links to them. Saving a list item whose imported ID starts or ends with spaces
changes that item. No migration.

Deployed ``e3dfd72`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``ec27001``, web and worker are active
with ``NRestarts=0``, the journal holds no warning since the start, ``just
smoke`` passes and the public resume pages and ``/jochen/`` and ``/katharina/``
are the same as before. On staging, in a transaction that was rolled back, a
token was added and changed through the inline endpoints. On production each of
the six JSON Resume catalog themes renders a synthetic resume with the same
length as before.
Rollback: deploy ``e3a4f99`` the same way; no database step.

2026-12-22 django-resume 2511c61
--------------------------------

``949ec22`` updates django-resume from ``a390659`` to ``2511c61``, a
restructuring without visible changes. Creating or changing a CV access token in
the admin works again; it failed with a server error since Django 6.0. No
migration.

Deployed ``949ec22`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``2511c61``, web and worker are active
with ``NRestarts=0``, the journal holds no warning since the start, ``just
smoke`` passes and the public resume pages and ``/jochen/`` and ``/katharina/``
are the same as before. On staging, in a transaction that was rolled back, a
token was saved through the admin form and a section through the inline form. On
production the deploy installed the six JSON Resume catalog themes again, and
each renders a synthetic resume with the same length as before.
Rollback: deploy ``91802c4`` the same way; no database step.

2026-12-22 django-cast 2d6cd96f and cast-bootstrap5 57bd1ec
-----------------------------------------------------------

``91802c4`` updates django-cast from ``3134014e`` to ``2d6cd96f`` and
cast-bootstrap5 from ``69e65dd`` to ``57bd1ec``: Back after paging, comments on
pages open for more than two hours, and Back and paging after a theme switch. No
migration.

Deployed ``91802c4`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``2d6cd96f``, web and worker are active
with ``NRestarts=0`` and ``just smoke`` passes. In Chromium without its
back/forward cache, Back to page 2 of the blog shows the whole page. On staging
an old tab opened page 2 in cast-react after a theme switch, and Back after
switching from cast-react showed the list.
Known rest: the paging request of an old tab after a switch to cast-vue still
answers HTTP 500. The fix is in cast-vue ``f7a69d1``, not in the pinned
``v0.0.30``.
Rollback: deploy ``b47fe63`` the same way; no database step.

2026-12-22 django-indieweb 7d5e999
----------------------------------

``6b694f3`` updates django-indieweb from ``1089ed5`` to ``7d5e999``, a
restructuring without visible changes. An oversized webmention fetch timeout in
the settings falls back to the default. No migration.

Deployed ``6b694f3`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``7d5e999``, web and worker have a new
invocation and are active with ``NRestarts=0``, the journal holds no warning
since the start and ``just smoke`` passes. The stored IndieWeb rows, the answers
of the IndieWeb endpoints to requests without a login or without data, four blog
pages, the RSS feed and ``/jochen/`` are the same as before. On staging, in a
transaction that was rolled back and with a mock HTTP transport, a webmention
went through endpoint and worker task with the same result as before. No
webmention was sent for the check.
Rollback: deploy ``33dcbb4`` the same way; no database step.

2026-12-22 django-cast 3134014e
-------------------------------

``33dcbb4`` updates django-cast from ``5b609cfe`` to ``3134014e``, a
restructuring without visible changes. No migration.

Deployed ``33dcbb4`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``.
Verified on both hosts: the venv names ``3134014e``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes. The blog feeds and the modal facets are the same bytes as
before; the facet counts API lists the same options in another order, which was
never defined.
Rollback: deploy ``203c429`` the same way; no database step.

2026-12-22 Webmention and Micropub fixes, django-indieweb 1089ed5
-----------------------------------------------------------------

``b3996e4`` updates django-indieweb from ``305d320`` to ``1089ed5``: spam
decisions last, unreachable link targets are reported, malformed Micropub JSON
is refused (:doc:`indieweb`). No migration.

Deployed ``b3996e4`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``1089ed5``, web and worker are active
with ``NRestarts=0``, the journal holds no warning, ``just smoke`` passes and the
stored webmentions are unchanged. In a fresh process with a mock HTTP transport
an unreachable target was reported as failed, a 204 counted as delivered,
umlauts of an ISO-8859-1 page and an MP4 recording were accepted. On staging, in
a transaction that was rolled back, a webmention set to ``spam`` stayed spam and
malformed JSON got 400. No webmention was sent for the check.
Rollback: deploy ``fafe0a6`` the same way; no database step. The old code shows
a webmention set to ``spam`` again when its source sends it once more.

2026-12-22 Outgoing webmentions in the background worker
--------------------------------------------------------

``55b179f`` queues the webmentions of a published post on the
``cast_transcripts`` worker instead of sending them inside the publishing
request (:doc:`indieweb`). No migration, no new service.

Deployed ``55b179f`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the
journal holds no warning and ``just smoke`` passes. In a fresh process with a
recording sender the newest public post reached the sender once, a draft and an
outdated revision did not. On staging the worker processed a queued delivery
with an unknown revision, which sends nothing. No post was published and no
webmention was sent for the check.
Rollback: deploy ``97e57d8`` the same way; no database step. Check first that no
``deliver_webmentions`` task is open: the old worker cannot run it.

2026-12-22 django-cast 5b609cfe
-------------------------------

``72579cc`` updates django-cast from ``a01faab0`` to ``5b609cfe``, so that feeds
keep words and code lines apart. No migration.

Deployed ``72579cc`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. Staging had been on ``e3d5ba8`` again since 06:42
CET, deployed from an older checkout; it now has the drafts change below too.
Verified on both hosts: the venv names ``5b609cfe``, web and worker are active
with ``NRestarts=0``, the journal holds no warning and ``just smoke`` passes. In
the blog feed 23 of 25 code blocks have line breaks (the other two have a single
line), before none did; the text of all 50 posts is otherwise unchanged.
Rollback: deploy ``057feda`` the same way; no database step.

2026-12-22 Micropub drafts and private posts, django-indieweb 305d320
---------------------------------------------------------------------

``d545748`` saves Micropub drafts as unpublished drafts and refuses private,
unlisted and unknown values with 400 (:doc:`indieweb`). It updates
django-indieweb from ``093b5d7`` to ``305d320``. No migration.

Deployed ``d545748`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``305d320``, web and worker are active
with ``NRestarts=0``, the journal holds no warning and ``just smoke`` passes.
Private, unlisted and unknown values got 400 and stored nothing, on staging
also with an uploaded photo. On staging a draft was missing from the blog
list, search, feed, sitemap and page API, and its address answered 404; the
test draft was deleted.
Rollback: deploy ``e3d5ba8`` the same way; no database step. Saved drafts stay
drafts, but the old code publishes new ones at once again.

2026-12-22 Micropub photos, line breaks and code, django-indieweb 093b5d7
-------------------------------------------------------------------------

``5f7c98f`` removes the GPS position from uploaded Micropub photos, stores line
breaks the CMS can open, keeps code languages such as ``c++`` and names the main
site in webmentions sent from the portfolio host's CMS (:doc:`indieweb`). It
updates django-indieweb from ``d5f9ddc`` to ``093b5d7``. No migration.

Deployed ``5f7c98f`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``093b5d7``, web and worker are active
with ``NRestarts=0``, the journal holds no warning and ``just smoke`` passes. On
staging an uploaded test photo came back without GPS fields and with its
rotation, and one that cannot be cleaned got 415; the test file was deleted.

``close_line_breaks`` found one ``<br>`` in one unpublished post, on both
hosts. It was applied after the nightly database backup of the same day; the
parsed text of all posts and the number of revisions are unchanged, and the
editor can open every stored text block. The backup file is in the home
directory of the site user; ``--restore`` (:doc:`indieweb`) undoes the change.
Rollback: deploy ``f534f29`` the same way; no database step, ``<br/>`` works
with the old code too.

2026-12-22 django-cast a01faab0
-------------------------------

``04fece5`` updates django-cast from ``744f42cc`` to ``a01faab0``. No migration.

Deployed ``04fece5`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``.
Verified on both hosts: the lock and the installed package name the commit, web
and worker are active with ``NRestarts=0``, the journal holds no warning and
``just smoke`` passes. The installed feed writer leaves out control characters;
no stored post or chapter title contains one.
Rollback: deploy ``8a0e765`` the same way; no database step.

2026-12-22 cast-bootstrap5 69e65dd and django-cast 744f42cc
-----------------------------------------------------------

``c437cf0`` updates cast-bootstrap5 from ``81144bd`` to ``69e65dd`` and
django-cast from ``813306ec`` to ``744f42cc``. No migration.
cast-vue and cast-react stay at ``v0.0.30`` and ``v0.0.13``: their ``main``
also contains the new looks, which are not released to the sites yet.

Deployed ``c437cf0`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``.
Verified on both hosts: the lock names both commits, web and worker are active
with ``NRestarts=0``, the journal holds no warning and ``just smoke`` passes.
A search without results keeps the chosen tag in the filter form. In a
browser a gallery opens again after paging and Back.
Rollback: deploy ``662b2cb`` the same way; no database step.

2026-12-22 django-indieweb develop d5f9ddc
------------------------------------------

``662b2cb`` updates django-indieweb from ``47a983a`` to ``d5f9ddc``. The
migration ``indieweb.0034`` widens ``Auth.state`` to 1024 characters.

Deployed ``662b2cb`` on 2026-12-22 to staging and then production with ``just
deploy-one homepage <host>``, after the nightly database backup of the same
day. No open database tasks before the production restart.
Verified on both hosts: the venv names ``d5f9ddc``, ``indieweb.0034`` is
applied, web and worker are active with ``NRestarts=0``, the journal holds no
warning and ``just smoke`` passes. The number of counted Webmentions is the
same as before. On staging a mention stored with a lowercase escape, a
fragment and no trailing slash was found under the page address, in a
transaction that was rolled back.
Rollback: deploy ``f9e4480`` the same way; no database step.

2026-12-20 django-cast develop b55e2c98
---------------------------------------

The editor API accepts contributor creation by slug at
``POST /blogs/api/editor/contributors/`` for editors with
``cast.add_contributor`` and, for scoped tokens, ``write``.
A diarization probe without a file at ``POST /blogs/api/editor/media/audios/``
no longer takes the per-user upload lease. Actual audio and video uploads
still shared that cache lease, so every upload, failed or not, blocked the
same person's next one for up to two hours. Since 2026-12-22 production
settings point ``CAST_MEDIA_UPLOAD_LOCK_DIR`` at ``upload-locks`` below
``DJANGO_CACHE_LOCATION``: a file lock refuses only uploads that run in
parallel and ends with the upload.
No migration is required.

2026-12-15 django-cast develop ba808d1c: video uploads, backfill_block_ids
--------------------------------------------------------------------------

``fed3d88`` relocks django-cast to ``develop`` ``e423033d``, which adds
``manage.py backfill_block_ids``; ``07cf3ae`` relocks to ``e40277d0``, which
fixes editor API video uploads above ``FILE_UPLOAD_MAX_MEMORY_SIZE`` (HTTP 500
for every file over 2.5 MB); ``99f7c8a`` relocks to ``ba808d1c``, which makes
the backfill skip posts it cannot fill safely. No migration. Local gate for
each: the whole ``pytest`` suite on PostgreSQL 17, 1670 passed.

``fed3d88`` went to staging only (22:57 UTC). There ``backfill_block_ids
--apply`` (22:59 UTC) added 656 ids in 208 posts, as its dry run had
reported; a second dry run reports 0, and live state, revisions and the
rendered latest revisions stayed unchanged.

``07cf3ae`` went to staging (23:28 UTC) and production (23:31 UTC),
``99f7c8a`` to staging (23:47 UTC) and production (23:48 UTC), each from a
clean detached worktree after a ``just pyinfra-check``. Before the production
deploy, ``just backup-homepage-production-db`` in ops-control stored Echoport
run 8654 (``backups/homepage-production-db/2026-12-15T23-30-11.tar.gz``).
Afterwards ``uv.lock`` on both hosts names ``ba808d1c``, web and worker are
active with ``NRestarts=0`` and no journal line at warning or higher, and
``just smoke`` answers 200. On staging a 9.5 MB MP4 uploaded with a token
through ``POST /blogs/api/editor/media/videos/`` answered 201; the video and
its files were deleted again. On production the same upload answered 429:
the per-user upload lease (two hours, kept after failures too) of an earlier
failed upload was still held. The production dry run of
``backfill_block_ids`` reports 656 ids in 208 posts, the same as staging;
it has not been applied on production. Rollback: deploy ``2ea01b2``
(django-cast ``3a59ca70``).

2026-12-13 cast-bootstrap5 main 81144bd without a pin
-----------------------------------------------------

``c949e60`` drops the hotfix pin below and relocks cast-bootstrap5 to
``main`` ``81144bd`` (only that line in ``uv.lock``); it empties the theme's
new ``additionalheaders`` feed links in the site's ``cast/bootstrap5/base.html``,
because ``blog_feed_links`` already names the feeds. ``358d6ce`` describes it
in the CHANGELOG. Local gate: the whole ``pytest`` suite on PostgreSQL 17, 1670
passed; the theme's 156 tests pass against django-cast ``3a59ca70``.

Deployed ``358d6ce`` on 2026-12-13 to staging (18:42 UTC) and production
(18:44 UTC) the same way as below, from a clean detached worktree of
``358d6ce``, each after a ``just pyinfra-check``. No migration applied.
Afterwards on both hosts cast-bootstrap5 ``direct_url.json`` names
``81144bd``, web and worker are active with ``NRestarts=0`` and no journal
line at warning or higher, ``just smoke`` answers 200, the headless gallery
check passes for Poel (5 galleries) and Schwerin (4) without JavaScript
errors, blog lists, posts, ``/jochen/`` and the front page name the RSS and
Atom feeds once each, and the feed detail page and both feeds answer 200.
The branches ``hotfix/gallery-ids`` and ``gallery-ids`` were deleted
afterwards. Rollback: deploy ``3db5ddb`` (pin ``e087663``, reachable only
while GitHub keeps the unreferenced commit) or ``ba424a5`` (``44aece3``,
without the gallery fix).

2026-12-13 cast-bootstrap5 gallery id hotfix
--------------------------------------------

``baf3d49`` pins cast-bootstrap5 to ``e087663`` (branch ``hotfix/gallery-ids``:
the deployed ``44aece3`` plus the gallery id fix that is also on the theme's
``main``) and moves only that line in ``uv.lock``. Galleries whose StreamField
blocks have no id, as in post 802 "Insel Poel", rendered
``imageGalleryModal-None`` in every gallery, so on a fresh page load the
thumbnails of galleries 2 to 5 opened the JPEG instead of the modal. Local
gate: the whole ``pytest`` suite on PostgreSQL 17 with the new lock, 1670
passed. No migration, settings or content change; post 802 was not saved
again.

Deployed ``baf3d49`` (last recorded deploy ``a5c0936``, main ``ba424a5``) on
2026-12-13 to staging (15:41 UTC) and production (15:43 UTC) with
``just deploy-staging`` and ``just deploy-production`` from ops-control
``5ed8a93c``, ``PROJECTS_ROOT`` at the parent of a clean detached worktree of
``baf3d49``, each after a ``just pyinfra-check`` that showed the source sync,
``uv sync``, migrations (none applied), collectstatic, the search index and
the restarts; on production also a ``ca-certificates`` package update and the
resume themes. Production had no ``READY`` or ``RUNNING`` task before the
deploy. Both deploys warned that the software inventory refresh found no
ops-deploy clone under that ``PROJECTS_ROOT``.

Afterwards on both hosts the venv's cast-bootstrap5 ``direct_url.json`` names
``e087663``, web and worker are active with ``NRestarts=0`` and no journal
line at warning or higher, and ``just smoke`` answers 200 for every page. A
headless Chromium clicked a thumbnail in every gallery of
``/blogs/das_claas_und_nora_blog/2026-08-20-poel/`` (no block ids, five
galleries, now ``gallery-auto-…``) and ``…/2026-08-19-schwerin/`` (block
UUIDs, four galleries), in reverse and in page order on fresh loads: each
click opened the gallery's own modal with the clicked image, next and
previous worked, the modal closed, and no JavaScript error occurred. Before
the deploy the same check failed for Poel galleries 2 to 5 on both hosts.
Rollback: deploy ``ba424a5`` the same way.

2026-12-11 rendition repair bound to the current source image
---------------------------------------------------------------

Deployed ``a5c0936`` (merge of the rendition repair change; last deploy
``c8280a6``, main before the merge ``f1a3b8a``) on 2026-12-11 at 11:02 UTC to
production with ``just deploy-one homepage`` from ops-control ``c122a188``,
``PROJECTS_ROOT`` at the parent of a clean detached worktree of ``a5c0936``,
after a ``just pyinfra-check`` that showed only the source sync and its restart
chain. Before the deploy the live copies of the five changed files matched
``f1a3b8a`` (``docs/deploy.rst``: its prose-only predecessor), and an itemized
``rsync --checksum --delete`` dry run with the deploy's exclusions changed only
those five files. No dependency, migration or settings change. Staging was not
deployed.

Afterwards the five live files match ``a5c0936``, the same dry run reports no
change, ``homepage`` and ``homepage-db-worker`` are active, the front page
answers 200, and ``manage.py regenerate_broken_renditions --help`` runs as the
site user. Rollback: deploy ``f1a3b8a`` the same way.

2026-12-11 django-cast 3a59ca70 (cast.0097 feed artwork, cast.0098)
--------------------------------------------------------------------

``b63389d`` moves django-cast ``develop`` from ``d46a0a64`` to ``3a59ca70`` in
``uv.lock`` (one line); ``7a1e828`` and ``c8280a6`` complete the CHANGELOG
entry. Local gate: the whole ``pytest`` suite on PostgreSQL 17 with the new
lock, 1656 passed.

Before the migration, ``just backup-homepage-production-db`` (ops-control)
stored Echoport run 8358,
``backups/homepage-production-db/2026-12-11T09-29-02.tar.gz`` (13570429
bytes, size checked). ``homepage-staging`` is disabled in Echoport, so staging
went without a backup.

Deployed ``c8280a6`` (last recorded deploy ``d483280``; ``192c95e`` was main
before the relock) on 2026-12-11 to staging (09:30 UTC) and production
(09:32 UTC) with ``just deploy-one homepage <host>`` from
ops-control ``dbe22bdb``, with ``PROJECTS_ROOT`` at the parent of a clean
worktree of ``c8280a6``, each after a ``just pyinfra-check`` that showed the
source sync, ``uv sync``, migrations, collectstatic, the search index and the
restarts. Production had no ``READY`` or ``RUNNING`` task before the deploy.

Before and after on both hosts: no ``ItunesArtWork`` row and no live podcast,
so ``cast.0097`` only added the ``feed_image`` column and made no JPEG;
``cast.0098`` changed help text. Afterwards ``showmigrations cast`` lists
0097 and 0098 as applied, the venv's django-cast ``direct_url.json`` names
``3a59ca70``, web and worker run since the restart with ``NRestarts=0`` and
no journal line at warning or higher; the front page, ``/blogs/``,
``/jochen/``, ``/katharina/``, ``/cms/login/`` and ``robots.txt`` answer 200,
``/jochen/`` advertises the blog's Atom and RSS feeds, both answer 200 with
their feed content type (RSS: 50 items), and the image the feed references
loads from CloudFront (200, ``image/webp``). On staging the same checks ran
on ``homepage.staging.django-cast.com`` (``staging.wersdoerfer.de`` is an old
``django_cast`` route whose backend is down, 502 before and after).

Rollback to ``192c95e``: on the current code run ``manage.py migrate cast
0096`` on the host (drops the empty ``feed_image`` column), then
``just pyinfra-check homepage <host>`` and ``just deploy-one homepage <host>``
with ``PROJECTS_ROOT`` at the parent of a clean checkout of ``192c95e``.

2026-12-10 Blog cover target by page ID
---------------------------------------

Deployed ``d483280`` (last recorded deploy ``e74e30f``) to staging and then to
production on 2026-12-10 with ``just deploy-one homepage staging`` /
``production`` from ops-control ``f73d714c``, with ``PROJECTS_ROOT`` at the
parent of a ``git archive`` export of ``d483280``. ``d483280`` adds
``update_blog_cover_image --blog-id`` (:doc:`development`); no dependency,
migration or ``.env`` change. ``just pyinfra-check`` on both hosts showed only
the source sync and the steps it triggers (plus the usual Node.js checks on
production). Local gates: pre-commit hooks on the changed files and
``homepage/core/tests/test_update_blog_cover_image.py`` on PostgreSQL 17
(43 passed).

Verified on staging and then on production: the deployed command file has the
sha256 of the export, both units are active with ``NRestarts=0``, the command
help lists ``--blog-id``, ``/`` answers 200 (production also
``/blogs/ephes_blog/`` and ``/sitemap.xml``) and the journal holds no warning
since the deploy.

Rollback: none needed for data; deploy ``6933cb3`` the same way to remove the
option.

2026-12-10 Image worklist in the content audit
----------------------------------------------

Deployed ``e74e30f`` (last recorded deploy ``c875889``) to staging and then to
production on 2026-12-10 with ``just deploy-one homepage staging`` /
``production`` from ops-control ``e853c1e6``, with ``PROJECTS_ROOT`` at the
parent of a clean worktree of ``e74e30f``. ``e74e30f`` adds
``content_audit --by-image`` (:doc:`media_utils`); no dependency, migration or
``.env`` change. ``just pyinfra-check`` on both hosts showed only the source
sync and the steps it triggers; an ``rsync --checksum`` dry run listed only the
changed files and the docs of ``00fc98c``. Local gates: pre-commit hooks on the
changed files and ``homepage/core/tests/test_content_audit.py`` on SQLite
(3 passed).

Verified on staging and then on production: the deployed command file has the
sha256 of the worktree, both units are active with ``NRestarts=0``, ``/`` and
``/blogs/ephes_blog/`` answer 200 and the journal holds no warning since the
deploy. A read-only ``content_audit --by-image --limit 3`` exits 0 and lists
one task per image.

Rollback: none needed for data; deploy ``00fc98c`` the same way to remove the
option.

2026-12-10 Stalled weeknote conversion diagnostic
-------------------------------------------------

Deployed ``c875889`` (last recorded deploy ``bde3c61``) to staging and then to
production on 2026-12-10 with ``just deploy-one homepage staging`` /
``production`` from ops-control ``450cc782``, with ``PROJECTS_ROOT`` at the
parent of a ``git archive`` export of ``c875889``. ``f97759a`` to ``c875889``
make ``convert_weeknote_links`` name the page ID and the budget flag to raise
when the first candidate of an invocation does not fit (:doc:`weeknote_links`);
no dependency, migration or ``.env`` change. ``just pyinfra-check`` on both
hosts showed only the source sync and the steps it triggers. Local gates:
flake8, black and isort on the changed files, Sphinx ``-W`` and
``homepage/core/tests/test_weeknote_links_converter.py`` on PostgreSQL 17
(185 passed).

Verified on staging and then on production: the deployed command file has the
sha256 of the export, both units are active with ``NRestarts=0``, ``/`` and
``/blogs/ephes_blog/`` answer 200 and the journal holds no warning since the
deploy. A read-only call ``convert_weeknote_links --max-body-bytes 1`` exits 1
with ``Partial run: page 244 exceeds the body budget; Increase
--max-body-bytes, keep the other flags and retry with --after-pk 0
--through-pk 815.``

Rollback: none needed for data; deploy ``bde3c61`` the same way to restore the
previous message.

2026-12-10 Rendition check before a repair
------------------------------------------

Deployed ``bde3c61`` (last recorded deploy ``c4616a2``) to staging at 13:35 UTC
and to production on 2026-12-10 at 13:38 UTC with
``just deploy-one homepage staging`` / ``production`` from ops-control
``450cc782``, with ``PROJECTS_ROOT`` at the parent of a ``git archive`` export
of ``bde3c61``. ``bde3c61`` adds ``regenerate_broken_renditions --check-only``
(:doc:`media_utils`); no dependency, migration or ``.env`` change.
``just pyinfra-check`` on both hosts showed only the source sync and the steps
it triggers. Local gates: flake8, black and isort on the changed files and
``homepage/core/tests/test_regenerate_broken_renditions.py`` on PostgreSQL 17
(57 passed).

Verified on staging and then on production: ``manage.py
regenerate_broken_renditions ephes_blog --check-only --limit 20`` reports
``present 19`` (staging) and ``present 20`` (production) with no missing or
unknown renditions and exit 0. Both units run with new PIDs and
``NRestarts=0``; ``/`` and ``/blogs/ephes_blog/`` answer 200 and the
production journal holds no warning since the deploy.

Rollback: none needed for data; revert ``bde3c61`` on main and redeploy as
above to remove the option.

2026-12-10 Security relock, database connections, single log lines
------------------------------------------------------------------

Deployed ``c4616a2`` (last recorded deploy ``58cbdc0``) to staging at 12:03 UTC
and to production on 2026-12-10 at 12:06 UTC with
``just deploy-one homepage staging`` / ``production`` from ops-control
``3b0ede08``, with ``PROJECTS_ROOT`` at the parent of a ``git archive`` export
of ``c4616a2``. ``da6201c`` relocks django-allauth 65.23.1, gunicorn 27.0.1
and psycopg 3.3.10 (no other locked package, no migration) and sets
``CONN_MAX_AGE`` 60, ``CONN_HEALTH_CHECKS`` and ``ATOMIC_REQUESTS = False``
(:ref:`database-connections`); ``23c69c0`` logs the application loggers once
from ``INFO`` (:ref:`logging`), drops two dead settings and the Ansible
bootstrap recipe. No ``.env`` change: both new variables have defaults.
``just pyinfra-check`` on both hosts showed only the source sync and the steps
it triggers. Before the deploy production held 13 of 100 PostgreSQL
connections. Local gates on PostgreSQL 17 (Python 3.15.2): the full suite
(1612 passed) and ``tests/migrations`` (8 passed) on ``c4616a2``, prek,
``uv lock --check``, ``makemigrations --check``, dependency audit, Sphinx.

Verified on staging and then on production: a read-only ``manage.py shell``
probe shows the four new package versions, ``CONN_MAX_AGE`` 60, health checks
on, ``ATOMIC_REQUESTS`` off and the ``cast`` logger at ``INFO`` without a
handler; ``uv.lock`` and ``config/settings/production.py`` on the host match
``c4616a2``. ``/``, ``/jochen/``, ``/blogs/ephes_blog/`` and its RSS feed
answer 200 on the gunicorn origin, the public site and the portfolio host
answer 200. The site keeps three idle connections to its database (production
26 of 100 in total). One unauthenticated ``GET /indieweb/micropub/?q=config``
(401) wrote its ``No authorization token provided`` warning twice into the
journal before the deploy and once after it. Both production units run with
new PIDs, ``NRestarts=0``, and their journals since the deploy hold no other
warning.

Rollback, only after the owner authorizes it: revert ``da6201c`` to
``c4616a2`` on main, then run ``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` at the parent of
a clean export of the reverted commit. No database step; the rollback returns
to the old packages without their security fixes. ``DJANGO_CONN_MAX_AGE=0`` in
``.env`` alone restores a connection per request.

2026-12-10 Wagtail 8.1.1, head metadata of the Django pages and blog lists
--------------------------------------------------------------------------

Deployed ``58cbdc0`` (last recorded deploy ``47c4f6c``) to staging at 10:29 UTC
and to production on 2026-12-10 at 10:31 UTC with
``just deploy-one homepage staging`` / ``production`` from ops-control
``27766cf4``, with ``PROJECTS_ROOT`` at the parent of a ``git archive`` export
of ``58cbdc0``. ``f12b091`` to ``58cbdc0`` move the lock from Wagtail 8.1 to
8.1.1 (seven security fixes, ``docs/development.rst``; no other locked package
changed, no migration), give ``/``, ``/jochen/`` and ``/katharina/`` a
description, author and Open Graph website card and ``/katharina/`` its own
title, and add a website card with the blog cover to the blog lists
(``docs/seo.rst``). The range also ships ``32da3ae`` and ``f4ce331``, the
read-only ``content_audit`` command. No setting or ``.env`` change.
``just pyinfra-check`` on both hosts showed only the source sync and the steps
it triggers (uv sync, migrate without migrations, collectstatic, search index,
on production the resume themes, restarts). Local gates on PostgreSQL 17: the
full suite (1671 passed) and ``tests/migrations`` (8 passed) once on
``58cbdc0``, prek, ``uv lock --check``, ``makemigrations --check``, Sphinx.

Verified on staging (tailnet route) and then on production: both hosts run
Wagtail 8.1.1. ``/``, ``/jochen/`` and ``/katharina/`` answer 200 with one
non-empty description, ``og:title`` equal to the title, ``og:url`` and
``og:type=website``; ``/katharina/`` is titled "Katharina".
``/blogs/ephes_blog/`` names the cover as a 1200x630 JPEG rendition from
CloudFront (answers 200, ``image/jpeg``) with ``summary_large_image``. The
RSS feed and the portfolio host answer 200. Both production units run with
new PIDs, ``NRestarts=0``, and their journals since the deploy hold no
warning.

Rollback, only after the owner authorizes it: revert ``f12b091`` to
``58cbdc0`` on main, then run ``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` at the parent of
a clean export of the reverted commit. No database step; the rollback returns
to Wagtail 8.1 without its security fixes.

2026-12-10 Media storage outside the settings, media Cache-Control, WhiteNoise order, document allowlist
--------------------------------------------------------------------------------------------------------

Deployed ``47c4f6c`` (last recorded deploy ``b18c111``) to staging at 09:24 UTC
and to production on 2026-12-10 at 09:26 UTC with
``just deploy-one homepage staging`` / ``production`` from ops-control
``7496111d``, with ``PROJECTS_ROOT`` at the parent of a ``git archive`` export
of ``47c4f6c``. ``9037b2c`` to ``47c4f6c`` move ``CustomS3Boto3Storage`` to
``homepage/core/storage.py`` (the storage path no longer imports
``config.settings.local``, which switched the shared template options to
debug), write new media objects with ``Cache-Control`` through
``AWS_S3_OBJECT_PARAMETERS``, list WhiteNoise once directly after
``SecurityMiddleware``, and limit Wagtail documents to
``WAGTAILDOCS_EXTENSIONS`` with a fixed ``Content-Type`` per extension
(``docs/documents.rst``). No migration, no dependency or ``.env`` change.
Before the deploy production held four documents (``.key``, ``.pdf``, two
``.zip``), all allowed, and no staged upload (read-only check).
``just pyinfra-check`` on both hosts showed only the source sync and the steps
it triggers. Local gates: prek on the range; on PostgreSQL 17
``test_document_extensions.py``, ``test_production_storage.py``,
``test_production_middleware.py``, ``test_storage_settings.py``, the other
``test_production_*.py`` and ``test_owner_security_decisions.py`` (107
passed); Sphinx build.

Verified on staging and then on production: with the production settings the
``default`` storage is ``homepage.core.storage.CustomS3Boto3Storage``
(``public-read``, no overwrite, ``CacheControl`` one week),
``config.settings.local`` is not imported, template debug is off, WhiteNoise is
listed once after ``SecurityMiddleware``, an ``.html`` document fails the
upload form and ``documents/x.pdf`` sent as ``text/html`` gets
``application/pdf`` (no object written). A static CSS file now answers with
``Referrer-Policy: same-origin`` and ``Cross-Origin-Opener-Policy:
same-origin`` (before the deploy only ``nosniff``). On production a rendition
created after the deploy (``width-97`` of the newest image) is served from
CloudFront with ``cache-control: max-age=604800, s-maxage=604800,
must-revalidate``. ``/``, ``/blogs/ephes_blog/``, ``/jochen/``,
``/sitemap.xml``, the RSS feed and the portfolio host answer 200; both units
run with new PIDs, ``NRestarts=0``, and their journals since the deploy hold
no warning. Existing S3 objects keep their metadata; a backfill is a separate
operations decision.

Rollback, only after the owner authorizes it: revert ``9037b2c`` to
``47c4f6c`` on main, then run ``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` at the parent of
a clean export of the reverted commit. No database step.

2026-12-10 Feed autodiscovery, Micropub photo alt text, guarded test_micropub
-----------------------------------------------------------------------------

Deployed ``b18c111`` (last recorded deploy ``93f8a5b``) to staging at 05:30 UTC
and to production on 2026-12-10 at 05:33 UTC as a routine code-only deploy
with ``just deploy-one homepage staging`` / ``production`` from ops-control
``b6d5053e``, with ``PROJECTS_ROOT`` at the parent of a ``git archive`` export
of ``b18c111``. The change adds RSS and Atom ``rel="alternate"`` links to the
blog list, the posts, ``/`` and ``/jochen/`` (``docs/seo.rst``), keeps the
alternative text of Micropub photos, and makes ``manage.py test_micropub``
refuse outside of ``DEBUG`` without ``--publish`` (``docs/indieweb.rst``). No
model, migration, setting or dependency change. ``just pyinfra-check`` on both
hosts showed only the source sync and the steps it triggers (uv sync, migrate
without migrations, collectstatic, search index, restarts).

Verified on staging (tailnet route) and then on production:
``/blogs/ephes_blog/``, a post, ``/`` and ``/jochen/`` answer 200 and name
``/blogs/ephes_blog/feed/rss.xml`` and ``/blogs/ephes_blog/feed/atom.xml``,
which both answer 200; the portfolio host's ``/`` names no alternate.
``manage.py test_micropub`` without ``--publish`` exits with 1 and creates
nothing on both hosts. Both production units run with new PIDs,
``NRestarts=0``, and their journals since the deploy hold no warning.

Rollback, only after the owner authorizes it: revert ``14908cf`` to
``b18c111`` on main, then run ``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` at the parent of
a clean export of the reverted commit. No database step and no static rebuild
are needed.

2026-12-10 Sitemaps, robots.txt Sitemap line, self-canonical list pages
-----------------------------------------------------------------------

Deployed ``93f8a5b`` (last recorded deploy ``f402189``) to production on
2026-12-10 at 03:29 UTC as a routine code-only deploy with
``just deploy-one homepage production`` from ops-control ``6445d2d9``, with
``PROJECTS_ROOT`` at the parent of a ``git archive`` export of ``93f8a5b``.
The change adds ``/sitemap.xml`` on both hosts, the ``Sitemap:`` line in
``robots.txt`` and self-canonical follow-up pages of the blog list
(``docs/seo.rst``); ``INSTALLED_APPS`` gains ``django.contrib.sitemaps`` and
``wagtail.contrib.sitemaps`` (no models, no migration). The range also ships
the development runner fixes and the removal of unused legacy files
(``959ef93`` to ``5077b0f``), which do not run on the host.
``just pyinfra-check homepage production`` showed only the source sync and the
steps it triggers (uv sync, migrate without migrations, collectstatic, search
index, restarts); no unit or environment change.

Verified after the deploy: ``https://wersdoerfer.de/sitemap.xml`` answers 200
with 277 entries, all on ``wersdoerfer.de``: the ephes blog and its 276 live,
public posts (the read-only count on the host is 277), no family blog entry
and not the placeholder ``/blogs/``. ``https://design.wersdoerfer.de/sitemap.xml``
answers 200 with the portfolio page and its 9 projects, all on
``design.wersdoerfer.de``. Each host's ``robots.txt`` ends with its own
``Sitemap:`` URL. ``/blogs/ephes_blog/?page=2`` (also with ``utm_source``)
names itself as canonical, the first page and ``?page=2&search=django`` name
the list. Both units run with new PIDs, ``NRestarts=0``, and their journals
since the deploy hold no warning.

Rollback, only after the owner authorizes it: revert ``b992f78`` and
``93f8a5b`` on main, then run ``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` at the parent of
a clean export of the reverted commit. No database step and no static rebuild
are needed.

2026-12-09 django-cast d46a0a64 (gallery signature lock, editor placeholders)
-----------------------------------------------------------------------------

``f402189`` moves django-cast ``develop`` from ``0ef9514f`` to ``d46a0a64`` in
``uv.lock`` (one line) and adds the CHANGELOG entry. The range ships three
django-cast commits: the gallery row lock before signature refreshes (a
demonstrated PostgreSQL race of two changes to one gallery), editor API
placeholders for stored paragraphs with inline media, and the explicit SHA-256
Voxhelm token fingerprint. No migration, settings, template, static file or
other dependency change.

Local gates: ``pytest homepage`` on PostgreSQL 17 (Python 3.15.2): 1557 passed;
the three failures were the known flaky ``test_dev_runner`` cleanup case,
unrelated to django-cast.

Deployed ``f402189`` over ``c8f6884`` on 2026-12-09 to staging (19:58 UTC)
and production (20:04 UTC) with ``just deploy-one homepage <host>`` from
ops-control ``8c392667``, with ``PROJECTS_ROOT`` at the parent of a clean
detached checkout of ``f402189``, each under the shared deploy lock of the host
held from the baseline check to the end of verification. Under the lock,
before deploy-one: all 445 tracked files of ``c8f6884`` matched on the host
(the only exact match among the recent commits); a file-level rsync dry run
with the deploy's excludes transferred only ``CHANGELOG``, ``uv.lock`` and
``docs/deploy.rst``; ``just pyinfra-check`` showed the source sync and the
steps it triggers (uv sync, migrate without migrations, collectstatic, search
index, restarts). No task result was ``READY`` or ``RUNNING``; the db worker
was stopped before deploy-one and no ``RUNNING`` row appeared. Results:
staging 22 and production 27 changed operations, no error. Verified on both hosts: ``uv.lock`` names ``d46a0a64`` and the venv's
django-cast ``direct_url.json`` names commit ``d46a0a64``; web and worker run
with new PIDs started after the deploy, ``NRestarts=0``, and the journals of
the new invocations hold no warning; the front page, ``/blogs/``, the blog, a post, its RSS feed, ``/jochen/``,
``/katharina/``, ``/cms/login/`` and ``robots.txt`` answered 200.

Rollback to ``c8f6884``, under the shared deploy lock of each host: stop
``homepage-db-worker.service`` (no task was ``READY`` or ``RUNNING`` before this
deploy; requeue a ``RUNNING`` row left by the stop only for an idempotent
task), then ``just pyinfra-check homepage <host>`` and ``just deploy-one homepage
<host>`` with ``PROJECTS_ROOT`` at the parent of a clean detached checkout of
``c8f6884``. Verify the venv's django-cast ``direct_url.json`` names
``0ef9514f``, new PIDs for both units and the smoke checks. No database or
static step: the range has no migration and no static file change.

2026-12-09 Newsletter integration (django-cast 0ef9514f, Django 6.1.4)
----------------------------------------------------------------------

``uv.lock`` moves django-cast ``develop`` from ``eebb9409`` to ``0ef9514f``
(0.2.71 development: email newsletter, migration ``cast.0095_newsletter``),
Django from 6.1.2 to 6.1.4 (the new django-cast requires it) and filelock from
4.2.9 to 4.4.1 (audit advisories). The site adds the newsletter signup section,
the newsletter link privacy middleware, the Sentry hooks and the sender rule
(``docs/newsletter.rst``). The newsletter stays **disabled**: it is a Wagtail
site setting, off by default, and was not switched on; no mail was sent.

Local gates on PostgreSQL 17 (Python 3.15.2): prek, dependency audit,
``makemigrations --check``, ``migrate`` on a fresh database, the docs build
with ``-W`` and ``pytest homepage`` (1559 passed; the one failure was the known
flaky ``test_dev_runner`` cleanup case, unchanged by this work).

Deployed ``c8f6884`` over ``19056df`` on 2026-12-09, staging at 18:24 and
production at 18:26 UTC (ops-control ``f82335dd``), each after
``just pyinfra-check`` showed only the source sync, migration, static files and
restarts. No task result was ``READY`` or ``RUNNING`` in production before it.
Verified on both hosts: ``uv.lock`` names ``0ef9514f`` and Django 6.1.4,
``cast.0095_newsletter`` is applied, ``manage.py check`` is clean, both units
are active with ``NRestarts=0`` and their journals held no warning; the front
page, the blog, a post, the RSS feed, ``/cms/login/`` and ``robots.txt``
answered 200 (production also ``/jochen/`` and ``/katharina/``); the blog shows
no signup form and the signup page answers 404 (newsletter off); a newsletter
confirmation URL is served without the analytics script and with
``Referrer-Policy: strict-origin``.

Rollback: as under "2026-11-27 django-cast 766c225f" below, with ``19056df``.
The new ``cast_newsletter*`` tables can stay (the old code ignores them); to
remove them, run ``manage.py migrate cast 0094`` with the new code before
deploying the old commit.

2026-12-01 django-cast 0.2.70
-----------------------------

``uv.lock`` moves django-cast ``develop`` from ``766c225f`` to ``eebb9409``,
the commit tagged ``0.2.70`` (GitHub release; the PyPI upload is pending).
Nothing else in the lock changed. django-cast adds no migration in this range
and ships rebuilt Vite bundles (new hashes only). The 0.2.70 upgrade actions
concern editor API clients, Voxhelm settings clients and primary/replica
routers; this site uses none of them (no ``DATABASE_ROUTERS``).

Local gates on PostgreSQL 17: dependency audit, prek, pytest on Python 3.15.2
(1542 passed) and 3.14 (1541 passed; the 2-3 failures are the known flaky
``test_dev_runner`` cleanup cases, which do not use django-cast), the migration tests (8 passed), ``makemigrations
--check``, 49 browser tests and the docs build with ``-W``.

Deployed ``f05f029`` over ``8c09e1b`` on 2026-12-01 at 14:00 (owner release
approval in chat the same day). No task result was ``READY`` or ``RUNNING``
before it; ``just pyinfra-check homepage production`` showed only the source
sync; ops-control ran at ``6f635abb``. Verified after it: the host's
``uv.lock`` and the installed ``django_cast-0.2.70`` name ``eebb9409``; both
units are active with new PIDs and ``NRestarts=0``; ``manage.py check`` is
clean; the front page, the blog, a post, the blog RSS feed, ``/cms/login/``,
``robots.txt`` and the portfolio answered 200, as did the static CSS/JS of
the post; the journal of both units held no warning after the restart.

Rollback: as under "2026-11-27 django-cast 766c225f" below, with the commit
before this change. No database step is needed.

2026-11-30 Feed availability and visibility fixes (cast-react v0.0.13, cast-vue v0.0.30)
----------------------------------------------------------------------------------------

``uv.lock`` moves cast-react from ``v0.0.12`` (``6a6ea776``) to the Git tag
``v0.0.13`` (``33e2547e``) and cast-vue from ``v0.0.29`` (``157ca3ae``) to the
Git tag ``v0.0.30`` (``c8f4480e``); neither is on PyPI. Nothing else in the lock
changed. No migration and no settings change. cast-react offers and recommends
only feed formats that cover the whole public podcast catalogue (a mixed
MP3/M4A catalogue no longer links an incomplete M4A feed), keeps django-cast's
page size on reload and respects the trailing-slash setting. cast-vue requires
django-cast 0.2.67 so linked feeds list only public posts, and fixes player
state, archive play buttons, preview parameters, scroll restoration and a
duplicate cover. Templates, template tags and static bundles only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change.

2026-11-29 Blog feeds label and single cover (cast-vue v0.0.29)
---------------------------------------------------------------

``uv.lock`` moves cast-vue from ``3f273332`` (version ``0.0.28``) to the Git tag
``v0.0.29`` (``157ca3ae``, not on PyPI). Nothing else in the lock changed. No
migration and no settings change. In the Vue.js theme, written blogs without
audio label the header link and the feed page "Feeds" instead of "Subscribe"
(podcasts keep "Subscribe"), and a post whose body starts with its own cover
image no longer shows that image a second time as the thumbnail beside the
title. Templates, template tags and static bundles only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change.

2026-11-28 Theme layouts (cast-react v0.0.12, cast-vue 3f27333)
---------------------------------------------------------------

``uv.lock`` moves cast-react from ``v0.0.11`` (``68b56333``) to ``v0.0.12``
(``6a6ea776``, Git tag, not on PyPI) and cast-vue from ``79283784`` to
``3f273332`` (Git commit, not on PyPI; the version stays ``0.0.28``). Nothing
else in the lock changed. No migration and no settings change. The two themes
get their own post-list layouts: React shows the show (cover, title, podcast
apps, follow links) as a left column with the episodes as cards beside it;
Vue.js is a centred magazine column with a cover masthead, the newest episode
as the lead story and filters folded into a bar above the posts. Follow links
(Mastodon, LinkedIn, ...) now appear below the podcast apps and on the
subscribe page as well as in the footer. Vue.js list and post requests send
``theme=vue`` to the pages API. Templates, template tags and static bundles only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change.

2026-11-28 M4A recommendation (cast-react v0.0.11, cast-vue 7928378)
--------------------------------------------------------------------

``uv.lock`` moves cast-react from ``v0.0.10`` (``febd84bb``) to ``v0.0.11``
(``68b56333``, Git tag, not on PyPI) and cast-vue from ``c52e95c2`` to
``79283784`` (Git commit, not on PyPI; the version stays ``0.0.28``). Nothing
else in the lock changed. No migration and no settings change. The subscribe
page of both themes recommends the most complete podcast feed and prefers M4A
(AAC) over MP3 when both cover every published episode; MP3 moves to the other
formats. The theme template tags run one extra aggregate query over the
podcast's episodes. Templates, template tags and the cast-vue static bundle only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change.

2026-11-27 Appearance menu (cast-react v0.0.10, cast-vue c52e95c)
-----------------------------------------------------------------

``uv.lock`` moves cast-react from ``v0.0.9`` (``6eee93f4``) to ``v0.0.10``
(``febd84bb``, Git tag, not on PyPI) and cast-vue from ``f71c75d5`` to
``c52e95c2`` (Git commit, not on PyPI; the version stays ``0.0.28``). Nothing
else in the lock changed. No migration and no settings change. Both themes
replace their light/dark cycle button with the same Appearance menu: the
header button shows the current choice (sun, moon or monitor) and opens Light,
Dark and System; System is the default and follows the device. The choice is
stored under the shared ``localStorage`` key ``cast-color-scheme`` and applied
by a small inline script before styles load; inline scripts carry
``csp_nonce`` when Django provides one. cast-vue also stops hidden gallery
dialogs in post bodies from covering the page. Templates and static bundles only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change.

Deployed ``9d05f9b`` on 2026-11-27 at 20:02 with ``just pyinfra-check homepage
production`` first, from an isolated clean ``PROJECTS_ROOT`` and ops-control
``14aae132``. Verified after it in Chrome and WebKit (phone and desktop, light and
dark) with React and Vue.js chosen on ``/blogs/ephes_blog/``: the header button
shows the setting and only opens the menu; Light, Dark and System apply,
persist and are set before the page paints on reload; keyboard selection
works; a choice made in React carries over to Vue.js; no console errors;
units active with ``NRestarts=0`` and no new journal warnings.

2026-11-27 cast-vue f71c75d
---------------------------

``uv.lock`` moves cast-vue from ``caa13867`` to ``f71c75d5`` (pinned Git
commit, not on PyPI; the version stays ``0.0.28``). Nothing else in the lock
changed. No migration and no settings change. This site delivers absolute
Wagtail URLs (``data-blog-url="https://wersdoerfer.de/blogs/ephes_blog/"``),
which the Vue.js router used as its base, so every in-app link started with
``/https://``. The router now uses the URL's path. Static bundle only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change.

Deployed ``018e0db`` on 2026-11-27 at 19:16 with ``just pyinfra-check homepage
production`` first, from an isolated clean ``PROJECTS_ROOT`` and ops-control
``14aae132`` (``caa1386`` went live at 18:44 as ``cb3ddbd``, with the broken
links). Verified after it in a browser with Vue.js chosen (phone and desktop,
light and dark) on ``/blogs/ephes_blog/`` (list, search filter, post, feed
page), ``/blogs/das_claas_und_nora_blog/`` and ``/blogs/select-theme/``: all
answer 200, no in-app link starts with ``/https://``, clicking a title, the
back link, Next and a category filter navigates correctly, the footer theme
menu switches to Bootstrap 5 and back; no console errors and no horizontal
overflow.

2026-11-27 cast-vue caa1386
---------------------------

``pyproject.toml`` pins cast-vue to the redesign commit ``caa13867`` (Git
commit, not on PyPI; the version stays ``0.0.28``) instead of following
``main``, and ``uv.lock`` moves it from ``b82a2e62``. Nothing else in the lock
changed. No migration and no settings change. Readers who choose Vue.js get the
redesigned theme (typography and colour tokens, light and dark mode, search,
filters, sort and numbered pagination, the theme's own audio player instead of
the Podlove Web Player, Subscribe links and a subscribe feed page, and a footer
on the page background). Templates, a template tag and static assets only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change; a reader who chose Vue.js then sees the old
``b82a2e6`` theme again.

2026-11-27 cast-react v0.0.9
----------------------------

``uv.lock`` moves cast-react from ``v0.0.8`` (``14dd4f6d``) to ``v0.0.9``
(``6eee93f4``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. In browsers with customizable selects
(current Chrome and Safari) the Month, Order and Site theme menus open on a
solid surface in the theme's light or dark colours instead of the translucent
system menu; older browsers keep their built-in menus. Static assets only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change; a reader who chose React then sees the system
menus again.

Deployed ``f0d3013`` on 2026-11-27 at 19:03 with ``just pyinfra-check homepage
production`` first, from an isolated clean ``PROJECTS_ROOT`` and a current
ops-control checkout. Verified after it in Chrome and Safari with React chosen
(phone and desktop, light and dark): the live page loads the 0.0.9 bundle, and
the Month and Site theme menus open on a solid surface in the page colours,
without console errors.

2026-11-27 cast-react v0.0.8
----------------------------

``uv.lock`` moves cast-react from ``v0.0.7`` (``78ecc24a``) to ``v0.0.8``
(``14dd4f6d``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. The header shows a labelled Subscribe link
(Feeds for written blogs), podcast blogs get app links (from
``CAST_FOLLOW_LINKS``; Overcast, Pocket Casts and Castro derived from the Apple
Podcasts id) on lists and episodes, the footer lists follow links, and the feed
page becomes a subscribe page. Static assets and templates only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change; a reader who chose React then sees the 0.0.7
feed icon and plain feed page again.

Deployed ``6ed9904`` on 2026-11-27 at 18:33 with ``just pyinfra-check homepage
production`` first, from an isolated clean ``PROJECTS_ROOT`` and a current
ops-control checkout. Verified after it in a browser with React chosen (phone
and desktop, light and dark): the header shows the labelled Subscribe (podcast)
or Feeds (blog) link, podcast lists and episodes show the app links, the feed
page shows the copyable feed address, and the footer lists the follow links.
The other themes answer 200 unchanged.

2026-11-27 cast-react v0.0.7
----------------------------

``uv.lock`` moves cast-react from ``v0.0.6`` (``e9beabd0``) to ``v0.0.7``
(``78ecc24a``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. Dropdowns draw their own arrow with room
to the right edge; the footer Site theme menu aligns with the header, stacks
on phones and also appears on Django-rendered pages (feed, transcript, plain
pages), except on the full theme chooser. Static assets and templates only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change; a reader who chose React then sees the 0.0.6
controls again.

Deployed ``067d9b1`` on 2026-11-27 at 17:56 with ``just pyinfra-check homepage
production`` first, from an isolated clean ``PROJECTS_ROOT`` and a current
ops-control checkout. Verified after it in a browser with React chosen (phone
and desktop, light and dark): on the blog post list the month and order dropdowns and the
footer Site theme menu show the inset arrow; the footer lines up with the
header and stacks on phones; choosing another theme there reloads the same page
in that theme. The theme chooser page shows no duplicate footer menu.

2026-11-27 cast-react v0.0.6
----------------------------

``uv.lock`` moves cast-react from ``v0.0.5`` (``b82b43cb``) to ``v0.0.6``
(``e9beabd0``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. List rows show only the post's overview
with a "Read more" link to the post page; the post page shows overview and
detail. Static assets only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change; a reader who chose React then sees the 0.0.5 list
again.

Deployed ``0f137f6`` on 2026-11-27 at 17:16 with ``just pyinfra-check homepage
production`` first, from an isolated clean ``PROJECTS_ROOT``. Verified after
it: the host's ``uv.lock`` names cast-react ``v0.0.6``; the units are active
with ``NRestarts=0`` and their journal since the deploy holds no warning or
error. In a browser with React chosen (phone and desktop): the blog post lists (first page, page 2, tag, month and search filters, the second blog) and a post
show only the overview with a Read more link, no detail part; the post page
shows overview and detail. The other themes answer 200 unchanged.

2026-11-27 cast-react v0.0.5
----------------------------

``uv.lock`` moves cast-react from ``v0.0.4`` (``8030bdad``) to ``v0.0.5``
(``b82b43cb``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. Tags and categories show the ten most-used
choices as pills; the rest open as a compact alphabetical index with counts
and a filter field. The custom date range folds below the month menu, list
rows show a cover only once, the phone header keeps navigation on one
scrolling line, and server pages use a centered column. Static assets only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change; a reader who chose React then sees the 0.0.4 look
again.

Deployed ``bb0375f`` on 2026-11-27 at 13:58 with ``just pyinfra-check homepage
production`` first. Verified after it: the host's ``uv.lock`` names cast-react
``v0.0.5``; the units are active with ``NRestarts=0`` and their journal since
the deploy holds no warning or error. In a browser with React chosen (phone
and desktop, light and dark): the blog post list with the tag filter (top tags, searchable index, choosing a tag filters the list), a post, the feed page and the theme chooser render in the theme's look. The other
themes answer 200 unchanged.

2026-11-27 cast-react v0.0.4
----------------------------

``uv.lock`` moves cast-react from ``v0.0.3`` (``6a949de5``) to ``v0.0.4``
(``8030bdad``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. The release orders the tag and category
filters by post count (12 shown, the rest behind "Show all"), shows months as
one select grouped by year, and renders the feed page, transcript pages, the
theme chooser and pages without a blog (imprint, account pages) with the
theme's header and styles. These pages load a small ``page`` entry from the
same Vite manifest instead of the React app; ``collectstatic`` picks it up.
``test_cast_react_theme.py`` checks for the new page layout instead of the old
plain page.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the commit before this change; a
reader who chose React then sees the 0.0.3 look again.

Deployed ``5a0be16`` on 2026-11-27 at 13:12 with ``just pyinfra-check homepage
production`` first. Verified after it in a browser with React chosen: the blog's
post list with the filter panel (top tags and month menu), a post, and the
theme chooser render in the theme's look.

2026-11-27 React theme (cast-react v0.0.3)
------------------------------------------

``uv.lock`` adds cast-react ``v0.0.3`` (``6a949de5``, from its Git tag; it is
not on PyPI). Nothing else in the lock changed. ``cast_react`` joins
``INSTALLED_APPS``, ``CAST_CUSTOM_THEMES`` offers it as "React" and the
production ``DJANGO_VITE`` reads its manifest from
``staticfiles/cast_react/manifest.json``. The package ships its built bundle,
so ``collectstatic`` picks it up and no Node.js build runs on the host. No
migration. No blog changes its theme: React is only used where a reader picks
it in the theme chooser (stored in the session) or an editor sets it.

Deployed ``9c70913`` over ``ebc7f51`` on 2026-11-27 at 11:44. No task result
was ``READY`` or ``RUNNING`` before it; ``just pyinfra-check homepage
production`` showed the source sync and its dependent steps; ops-control ran at
``9c555d76``. Verified after it: the host's ``uv.lock`` names cast-react
``v0.0.3`` (``6a949de5``) and ``staticfiles/cast_react/`` holds the bundle;
both units are active with ``NRestarts=0``; ``/``, the blog, its RSS feed and
``robots.txt`` answered 200. In a browser the theme chooser offers React;
choosing it shows the blog's post list and a post in the React theme, the
chooser page itself and the account pages still render, and choosing Bootstrap
5 again restores the previous look. The other themes answer 200 unchanged
(``?theme=`` for bootstrap5, vue, bootstrap4 and plain). The journal since the
deploy holds only the known CSP report-only notices on ``/blogs/``.

Rollback: the sequence under "2026-11-27 django-cast 766c225f" below, with
the commit before this change, including the emptied ``staticfiles``. No
database step is needed, unless an editor has since saved React as a theme:
first check ``manage.py shell`` for ``Blog.objects.filter(template_base_dir="react")``
and ``TemplateBaseDirectory.objects.filter(name="react")`` (both in
``cast.models``) and set any match back to its previous theme in the Wagtail
admin and publish it (a draft leaves the live theme on React), then rerun the
queries; django-cast keeps using a stored ``react`` after the package is
gone. A reader whose session still names ``react`` falls back to the site's
theme on its own.

2026-11-27 django-cast 766c225f, cast-bootstrap5 44aece3, django-indieweb 47a983a
---------------------------------------------------------------------------------

``uv.lock`` moves django-cast ``develop`` from ``d4f29f33`` to ``766c225f``
(still 0.2.70 development state), cast-bootstrap5 from ``8a11f2b`` to
``44aece3`` and django-indieweb ``develop`` from ``3faf52a`` to ``47a983a``.
Nothing else in the lock changed. No package adds a migration in these
ranges; django-cast and cast-bootstrap5 ship new Vite bundles and manifests.
The upgrade actions in django-cast 0.2.70 concern the editor API, Voxhelm
settings clients and primary/replica routers; this site uses none of them (no
``DATABASE_ROUTERS``).

Local gates on PostgreSQL 17: dependency audit, prek, npm test (25 passed),
pytest on Python 3.15.2 and 3.14 (1454 passed each), the migration tests (8
passed), 49 browser tests and the docs build with ``-W``.

Deployed ``4c732aa`` over ``7ed91ed`` on 2026-11-27 at 08:44 (owner approval
in chat the same day; the only other change since ``7ed91ed`` is the deploy
history). No task result was ``READY`` or ``RUNNING`` before it; ``just
pyinfra-check homepage production`` showed only the source sync; ops-control
ran at ``49b3ab74``. Verified after it: the host's ``uv.lock`` names the three
new revisions; both units are active with new PIDs and ``NRestarts=0``; the
front page, the blog, a post, the blog RSS feed, the Claas und Nora blog, one
of its posts and its RSS feed, ``/cms/login/`` and ``robots.txt`` answered
200 and the static CSS/JS of a post and the front page answered 200; the
journal of both units held no error for the first ten minutes and no warning
that was not already logged before the deploy (CSP report-only notices on
``/blogs/`` and 404s for unknown URLs). The Claas und Nora RSS feed still takes about
3.2 s uncached; its cost is not the storage size lookup.

Rollback to ``7ed91ed``, under the shared production deploy lock:

1. As root stop ``homepage.service`` and ``homepage-db-worker.service``.
2. As the ``homepage`` user empty ``/home/homepage/site/staticfiles`` (what
   ``collectstatic --clear`` does), for the reason given in step 3 of the
   2026-11-25 relock rollback below.
3. In ops-control run ``just pyinfra-check homepage production`` and
   ``just deploy-one homepage production`` with ``PROJECTS_ROOT`` pointing at
   the parent of a clean checkout of the previous commit.

No database step is needed.

2026-11-26 Weeknote link sections keep order and visible spaces
---------------------------------------------------------------

Deployed ``7ed91ed`` (last recorded deploy ``9e32eac``) on 2026-11-26 at 17:53
as a routine code-only deploy. The change sits in the manually run
``convert_weeknote_links`` command: every converted link section becomes its
own ``weeknote_links`` block, so adjacent sections keep their order and a
repeated heading, and a list with a nonbreaking or other visible space between
its items stays rich text. No service code path changes. No migration,
settings, static file, dependency or unit change; ``just pyinfra-check homepage
production`` showed only the source sync; ops-control ran at ``67d841c7``.

Verified after the deploy: ``converter.py``, ``CHANGELOG.md``,
``docs/weeknote_links.rst`` and ``uv.lock`` on the host equal ``7ed91ed``; both
units are active with new PIDs and ``NRestarts=0``; the journal of both units
since the deploy holds no warning or error; the front page, the blog, its RSS
feed and ``robots.txt`` answered 200. A read-only in-memory probe of
``convert_paragraph_html`` on the host returned three blocks for a Software,
Articles, Software sequence and kept a list with ``&nbsp;`` between its items
unconverted. The command itself was not run.

Rollback, only after the owner authorizes it: revert ``5a301a3`` and
``25996b8`` on main, then run ``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` pointing at the
parent of a clean checkout of the reverted commit. No database step and no
static rebuild are needed.

2026-11-26 robots.txt for the blog filter URLs
----------------------------------------------

Deployed ``9e32eac`` (last recorded deploy ``3d35925``) on 2026-11-26 at 16:42
as a routine code-only deploy. ``robots.txt`` now disallows the blog index
filter parameters ``date_facets``, ``tag_facets`` and ``category_facets``, as
first (``/*?tag_facets=``) or later (``/*?*&tag_facets=``) query parameter;
crawlers walked every filter combination (about 40% of all requests). The only
other change since ``3d35925`` is documentation. No migration, settings, static
file, dependency or unit change; ``just pyinfra-check homepage production``
showed only the source sync; ops-control ran at ``8ff629a4``.

Verified after the deploy: ``https://wersdoerfer.de/robots.txt`` serves the new
rules; the front page, the blog, its second page and its RSS feed answered 200;
both units are active with new PIDs and ``NRestarts=0``; the journal of both
units since the deploy holds no warning or error.

Rollback, only after the owner authorizes it: revert ``9e32eac`` on main, then
run ``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` pointing at the
parent of a clean checkout of the reverted commit. No database step and no
static rebuild are needed.

2026-11-26 Lossless weeknote prose and attributed sections
----------------------------------------------------------

Deployed ``3d35925`` (last recorded deploy ``7b5d19e``) on 2026-11-26 at 13:08
as a routine code-only deploy. The change sits in the manually run
``convert_weeknote_links`` command: top-level prose next to a converted section
keeps escaped text, HTML comments and nonbreaking spaces; a refused section
keeps the blank text between its heading and list; sections whose heading,
list, items, primary or source links carry attributes the structured block
cannot keep stay rich text. No service code path changes. No migration,
settings, static file, dependency or unit change; ops-control ran at
``8bb3ca0d``.

Verified after the deploy: ``converter.py``, ``CHANGELOG.md``,
``docs/weeknote_links.rst`` and ``uv.lock`` on the host equal ``3d35925``; both
units are active with new PIDs and ``NRestarts=0``; the journal of both units
since the deploy holds no warning or error; the front page, the blog and its
RSS feed answered 200. The command was not run.

Rollback, only after the owner authorizes it: revert the commits from
``81ce3c7`` to ``3d35925`` on main, then run
``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` pointing at the
parent of a clean export of the reverted commit. No database step and no
static rebuild are needed.

2026-11-26 Cover image staging checks
-------------------------------------

Deployed ``7b5d19e`` over ``7cdbd2b`` on 2026-11-26 at 04:01 as a routine
code-only deploy. The change sits in the manually run
``update_blog_cover_image`` command: every staging write must accept the full
chunk and the staged file must match the source byte count before the image is
handed to Wagtail, and both temporary ``pre_save`` upload receivers are
disconnected even if registering the second one fails. No service code path
changes. No migration, settings, static file, dependency or unit change;
ops-control ran at ``204ad6b6``, and the pyinfra-check table was byte-equal to
the one of the previous deploy.

Verified after the deploy: ``update_blog_cover_image.py``, ``CHANGELOG.md``,
``docs/development.rst`` and ``uv.lock`` on the host equal ``7b5d19e``; both
units got new PIDs with ``NRestarts=0``; ``manage.py check`` under production
settings reports no issue; a read-only import probe
(``default_transaction_read_only=on``) shows the deployed command carries the
short-write and staged-size checks and connects the receivers inside the
``try`` block; the front page, the blog, its RSS feed, a post and the portfolio
host answered 200; the journal of both units since the deploy holds no warning
or error. The command was not run.

Rollback, only after the owner authorizes it: revert ``7b5d19e`` on main, then
run ``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` pointing at the
parent of a clean export of the reverted commit. No database step and no
static rebuild are needed.

2026-11-26 Weeknote link conversion fidelity
--------------------------------------------

Deployed ``cfc01db`` over ``e394eba`` on 2026-11-26 at 00:14 as a routine
code-only deploy. The change sits in the legacy weeknote link converter, which
only the manually run ``convert_weeknote_links`` command calls: escaped text in
source labels and descriptions stays text (``1dd1480``), sections whose
heading, list, items or links carry a fragment target stay legacy rich text with
a warning (``80633bf``, ``cfc01db``), and the heading lookahead no longer copies
the remaining nodes (``8838294``). No service code path changes. No migration,
settings, static file, dependency or unit change; ops-control ran at
``204ad6b6``, and the pyinfra-check table was byte-equal to the steady one of
the previous deploy (only ``Sync homepage source`` changes content).

Verified after the deploy: ``converter.py``, ``CHANGELOG.md``,
``docs/weeknote_links.rst`` and ``uv.lock`` on the host equal ``cfc01db``; both
units got new PIDs with ``NRestarts=0``; ``manage.py check`` under production
settings reports no issue; a read-only shell probe
(``default_transaction_read_only=on``) converts two synthetic in-memory
paragraphs with the deployed converter and shows an item ``id`` keeping its
section as rich text with the fragment-anchor warning; the front page, the blog,
its RSS feed, a post, the facet API and the portfolio host answered 200; the
journal of both units since the deploy holds no warning or error. No weeknote
was converted.

Rollback, only after the owner authorizes it: revert ``1dd1480``..``cfc01db``
on main, then run ``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` pointing at the
parent of a clean export of the reverted commit. No database step and no
static rebuild are needed.

2026-11-25 Webmention site paths on the publishing database, seeding site recheck
---------------------------------------------------------------------------------

Deployed ``e394eba`` over ``22df569`` on 2026-11-25 at 22:54 as a routine
code-only deploy. Runtime change: an outgoing Webmention resolves its source
URL before and after rendering from site root paths read on the publishing
database (``b5112c1``, building on ``896fcb7``, which this deploy ships too).
Also shipped, without a service caller: ``seed_portfolio`` rechecks the default
site after locking its parent page (``e394eba``). No migration, settings,
static file, dependency or unit change; ops-control ran at ``204ad6b6``. Before
the deploy no task result was queued or running, and the pyinfra-check table
was the steady one (only ``Sync homepage source`` changes content).

Verified after the deploy: the changed files and ``uv.lock`` on the host equal
``e394eba``; both units got new PIDs with ``NRestarts=0``; ``manage.py check``
under production settings reports no issue; a read-only shell probe
(``default_transaction_read_only=on``) shows the new
``_uncached_site_root_paths(database)`` signature and returns the two live site
roots; the front page, the blog, its RSS feed, a post, the portfolio host and
``/cms/login/`` answered 200, as did the CSS and JS the blog references; the
journal of both units since the deploy holds no warning or error. The
publishing-alias resolution itself runs only when a post is published and is
covered by tests only.

Rollback, only after the owner authorizes it: revert ``b5112c1`` and
``e394eba`` on main, then run ``just pyinfra-check homepage production`` and
``just deploy-one homepage production`` with ``PROJECTS_ROOT`` pointing at the
parent of a clean export of the reverted commit. No database step and no
static rebuild are needed.

2026-11-25 django-cast d4f29f33, cast-bootstrap5 8a11f2b, django-indieweb 3faf52a
---------------------------------------------------------------------------------

Deployed ``22df569`` over ``c356620`` on 2026-11-25 at 17:31 (owner approval in
chat the same day). Also shipped from main: the Webmention source URL recheck
after rendering (``fbd36a4``, ``7ea3e90``) and the operator command changes
``5cd2fe6`` and ``34e075f``. The pyinfra-check table was the steady one (no unit
change). Before the deploy no task result was queued. Verified after the
deploy: the host's ``uv.lock`` names the three new revisions; ``showmigrations``
lists ``indieweb.0032`` and ``indieweb.0033`` as applied; ``manage.py check``
under production settings reports no issue; both units got new PIDs with
``NRestarts=0``; the front page, the blog, the RSS feed, a post, the portfolio
host and ``/cms/login/`` answered 200 and the static CSS/JS they reference
answered 200; the journal of both units held no warning or error for the
first ten minutes.

``uv.lock`` moves django-cast ``develop`` from ``e0c632ad`` to ``d4f29f33``
(0.2.70 development state), cast-bootstrap5 from ``b7f16729`` to ``8a11f2b``
(gallery opening fixes) and django-indieweb ``develop`` from ``7ab7a8ef``
(before 0.7.0) to ``3faf52a`` (0.7.1 plus the unreleased 0.7.2 changes).
Nothing else in the lock changed. django-cast adds no migration in this range.
django-indieweb adds ``indieweb.0032`` (two nullable columns) and
``indieweb.0033`` (``failure_attempts``, a non-null JSON column without a
database default) on ``WebmentionOutboundTarget``; the deploy's ``migrate``
applies them. One homepage test changed: the Micropub source query budget
counts the token recheck on the write database (9 → 10 queries).

Migration window: between ``migrate`` and the unit restarts the old code
still serves. If a post is published in that window, its outbound Webmention
targets cannot be stored, the delivery failure is logged and swallowed, and
the publication itself succeeds. Precondition for the deploy: nobody publishes
while it runs, and no ``READY`` or ``RUNNING`` task result is queued.

Local gates on PostgreSQL 17: audit, prek, npm test, pytest on Python 3.15.2
and 3.14 (1367 passed each), the migration tests, 49 browser tests and the
docs build; ``manage.py check`` reports no ``indieweb`` issue.

Rollback to the live commit (``c356620``), under the shared production deploy
lock:

1. As root stop ``homepage.service`` and ``homepage-db-worker.service``.
2. If ``indieweb.0033`` was applied: the old code does not know
   ``failure_attempts`` (a non-null column without a database default), so
   reverse it with the new code that is still installed, as the ``homepage``
   user with the site ``.env``: ``manage.py migrate indieweb 0032``. This
   drops the per-attempt failure history and keeps the aggregate failure
   count, so the old code can insert outbound targets again and a later
   upgrade does not count stale attempts.
3. As the ``homepage`` user empty ``/home/homepage/site/staticfiles`` (what
   ``collectstatic --clear`` does). The deploy's plain ``collectstatic`` skips
   source files that are not newer than the collected copy, and the older
   packages come from the uv cache with older timestamps, so without this the
   newer Vite manifests of django-cast and cast-bootstrap5 would stay next to a
   ``staticfiles.json`` for the old lock and pages could fail with HTTP 500.
4. In ops-control run ``just deploy-one homepage production`` with
   ``PROJECTS_ROOT`` pointing at the parent of a clean checkout of
   ``c356620``. Its ``collectstatic`` fills the empty directory from the old
   packages, and the deploy starts both units again.

2026-11-25 Portfolio settings per site database and parity-checked deploy
-------------------------------------------------------------------------

Deployed ``c356620`` over ``75ee1e3``. The only runtime change is in the
portfolio (``7e0e198``): per-site shell and legal settings are read from the
database alias of the request's Wagtail site, and a draft project preview with
exactly one public sibling now recommends it. On production the site comes from
the default database and nine projects are public, so public pages render as
before. Also shipped, without a runtime caller: the ``CastURLResolver`` changes
(``e42c22c``; django-indieweb does not call it), the manually run
``regenerate_broken_renditions`` command (``9e2bbc5``), the contributor scripts
``scripts/subset_saira_fonts.py`` and ``scripts/get_video_data.py``
(``e446404``, ``5a9a421``), tests (``70395f2``) and a changelog wording fix
(``c356620``). No migration, settings, static file, dependency or ops-control
change; ops-control ran at ``bc906814``.

Gated under the shared production deploy lock, held from the first check to the
end of verification. Before the lock, a local preflight rebuilt both manifests
from the git objects and compared them byte for byte with the staged ones.
Under the lock, before deploy-one: all 437 tracked files of ``75ee1e3`` matched
on the host; the pyinfra-check table equalled the reviewed one row for row (only
``Install ca-certificates`` may vary with the apt cache); a file-level rsync dry
run with the deploy's arguments transferred exactly the 16 changed files; and a
read-only probe of the portfolio pages on the gunicorn origin
(``127.0.0.1:10013``, ``Host: design.wersdoerfer.de``) recorded a baseline:
status, body digest and length of the index, the eleven pages it links to and
one missing path, with every listener owned by ``homepage.service``. Verified
after the deploy: all 437 tracked files on the host equal ``c356620``; both
units got new PIDs and kept them for 120 seconds; the front page, the blog RSS
feed and the portfolio host answered 200; the same origin probe returned
records identical to the baseline; the journal of both units since the deploy
holds no traceback or error; and the Fediverse proxy on the origin still
answered like the fedi host. The draft-preview recommendation and a routed site
database are covered by tests only.

Rollback, only after the owner authorizes it: back to ``75ee1e3`` through the
reviewed wrapper of this deploy (``deploy.sh rollback``), not through a bare
``just deploy-one``. Under the shared production deploy lock the wrapper checks
that every tracked host file equals ``75ee1e3`` or is one of the 16 changed
files at its ``c356620`` content, that the pyinfra-check table lists the
reviewed operations by name in the same order, and that a file-level rsync dry
run transfers only those files. In that table, operations that already showed
a change in the reviewed forward table may differ; an operation that showed
none must still show none, except ``Install ca-certificates`` (varies with the
apt cache) and ``Start homepage.service`` / ``Start homepage-db-worker.service``
(a failed forward run can leave a unit stopped). It then runs deploy-one with
``PROJECTS_ROOT`` pointing at the parent of a clean checkout of ``75ee1e3`` and
repeats the post-deploy verification against ``75ee1e3``, including the
portfolio probe against the forward run's baseline. The wrapper belongs to
this deploy's bundle; if that bundle is no longer available, a rollback needs a
newly reviewed plan with the same gates. No database step and no static
rebuild are needed.

2026-11-25 Webmention recheck after rendering and bounded target diagnostics
----------------------------------------------------------------------------

Deployed ``75ee1e3``: an outgoing Webmention checks again after rendering that
the same revision is still live and publicly accessible on the publishing
database, so a restriction or a newer publication arriving while the post is
rendered suppresses the delivery (``ac24c90``); target diagnostics escape
non-printable characters and stop at 256 characters (``4037fc1``);
``5172904`` and ``75ee1e3`` only reword the rollback note of the previous
entry. No migration, settings, static file, dependency or ops-control change.

Gated under the shared production deploy lock, held from the first check to the
end of verification. Before the lock, a local preflight rebuilt both manifests
from the git objects of ``5385441`` and ``75ee1e3`` and compared them byte for
byte with the staged ones. Under the lock, before deploy-one: all 437 tracked
files of ``5385441`` matched on the host; the pyinfra-check table equalled the
reviewed one row for row (only ``Install ca-certificates`` may vary with the
apt cache); and a file-level rsync dry run with the deploy's arguments
transferred exactly the six changed files. Verified after the deploy: all 437
tracked files on the host equal ``75ee1e3``; both units got new PIDs and kept
them for 120 seconds; the front page, the blog RSS feed and the portfolio host
answered 200; the journal of both units since the deploy holds no traceback or
error; and the Fediverse proxy on the gunicorn origin still answered like the
fedi host. The changed code runs only when a post is published, so production
did not exercise it; the new behaviour is covered by the tests only.

Rollback, only after the owner authorizes it: back to ``5385441`` through the
reviewed wrapper of this deploy (``deploy.sh rollback``), not through a bare
``just deploy-one``. Under the shared production deploy lock the wrapper checks
that every tracked host file equals ``5385441`` or is one of the six changed
files at its ``75ee1e3`` content, that the pyinfra-check table lists the
reviewed operations by name in the same order, and that a file-level rsync dry
run transfers only those six files. In that table, operations that already
showed a change in the reviewed forward table may differ; an operation that
showed none must still show none, except ``Install ca-certificates`` (varies
with the apt cache) and ``Start homepage.service`` /
``Start homepage-db-worker.service`` (a failed forward run can leave a unit
stopped, and starting it again is part of the recovery). It then runs
deploy-one from a fresh ops-control worktree with ``PROJECTS_ROOT`` pointing
at the parent of a clean checkout of ``5385441`` and repeats the post-deploy
verification against ``5385441``. The wrapper belongs to this deploy's bundle;
if that bundle is no longer available, a rollback needs a newly reviewed plan
with the same gates. No database step and no static rebuild are needed.

2026-11-25 Fediverse proxy late deadline and resolver failures
--------------------------------------------------------------

Deployed ``5385441``: the Fediverse ``.well-known`` proxy rejects a response
that completes after the 10 s deadline with ``504``, even when the shutdown
timer runs late, by checking the elapsed time after the upstream headers and
after reading and closing the response stream (``2a6dfe5``); an unexpected
exception in the DNS resolver thread now returns ``502`` and releases the
resolver slot instead of failing the request with a server error
(``7f7cd5e``); ``5385441`` corrects the wording in the docs and changelog. No
migration, settings, static file, dependency or ops-control change. On
production Traefik sends the public ``.well-known`` paths straight to Mastodon,
so public requests do not reach this proxy; it is the fallback when that route
is switched off.

Gated under the shared production deploy lock, held from the first check to the
end of verification: before deploy-one, all 437 tracked files of ``2a2d4d4``
matched on the host; the pyinfra-check table equalled the reviewed one row for
row (only ``Install ca-certificates`` may vary with the apt cache); and a
file-level rsync dry run with the deploy's arguments transferred exactly the
six changed files. Verified after the deploy: all 437 tracked files on the host
equal ``5385441``; both units got new PIDs and kept them for 120 seconds; the
front page, the blog RSS feed and the portfolio host answered 200; the journal
of both units since the deploy holds no traceback or error; and a GET of
``/.well-known/nodeinfo`` on the gunicorn origin (``127.0.0.1:10013``, every
listener in ``homepage.service``) answered 200 from the Django proxy
(``Vary: Accept``) with the upstream's ``Cache-Control`` and the same body as a
direct request to the fedi host. This is a regression check of the changed
fetch path; the late-deadline ``504`` and the resolver ``502`` need fault
injection and are covered by the tests only.

Rollback, only after the owner authorizes it: back to ``2a2d4d4`` through the
reviewed wrapper of this deploy (``deploy.sh rollback``), not through a bare
``just deploy-one``. Under the shared production deploy lock the wrapper checks
that every tracked host file equals ``2a2d4d4`` or is one of the six changed
files at its ``5385441`` content, that the pyinfra-check table lists the
reviewed operations by name in the same order, and that a file-level rsync dry
run transfers only those six files. In that table, operations that already
showed a change in the reviewed forward table may differ; an operation that
showed none must still show none, except ``Install ca-certificates`` (varies
with the apt cache) and ``Start homepage.service`` /
``Start homepage-db-worker.service`` (a failed forward run can leave a unit
stopped, and starting it again is part of the recovery). It then runs
deploy-one from a fresh ops-control worktree with ``PROJECTS_ROOT`` pointing
at the parent of a clean checkout of
``2a2d4d4`` and repeats the post-deploy verification against ``2a2d4d4``. The
wrapper belongs to this deploy's bundle; if that bundle is no longer available,
a rollback needs a newly reviewed plan with the same gates. No database step
and no static rebuild are needed.

2026-11-25 Fediverse proxy cache directives and response close
--------------------------------------------------------------

Deployed ``2a2d4d4``: the Fediverse ``.well-known`` proxy passes every upstream
``Cache-Control`` field on, joined in upstream order (``2f22f39``), and closes
the upstream response once the bounded body read finishes or fails
(``2a2d4d4``). No migration, settings, static file, dependency or ops-control
change. On production Traefik sends the public ``.well-known`` paths straight
to Mastodon, so public requests do not reach this proxy; it is the fallback
when that route is switched off.

Gated under the shared production deploy lock, held from the first check to the
end of verification: before deploy-one, all 437 tracked files of ``3151d42``
matched on the host; the pyinfra-check table equalled the reviewed one row for
row (only ``Install ca-certificates`` may vary with the apt cache); and a
file-level rsync dry run with the deploy's arguments transferred exactly the
five changed files. Verified after the deploy: all 437 tracked files on the host
equal ``2a2d4d4``; both units got new PIDs and kept them for 120 seconds; the
front page, the blog RSS feed and the portfolio host answered 200; the journal
of both units since the deploy holds no traceback or error; and a GET of
``/.well-known/nodeinfo`` on the gunicorn origin (``127.0.0.1:10013``, every
listener in ``homepage.service``) answered 200 from the Django proxy
(``Vary: Accept``) with the upstream's ``Cache-Control`` and the same body as a
direct request to the fedi host. The upstream sends a single ``Cache-Control``
field, so the multi-field join is covered by the tests, not by this check.

Rollback: ``just deploy-one homepage production`` from a fresh ops-control
worktree, with ``PROJECTS_ROOT`` pointing at the parent of a clean checkout of
``3151d42``. No database step and no static rebuild are needed.

2026-11-25 Rendition repair transaction guard and blog deduplication
--------------------------------------------------------------------

Deployed ``3151d42``: ``regenerate_broken_renditions`` refuses an enclosing
transaction before it touches rendition storage and saves each repaired row in
its own durable transaction (``711d73b``), and it scans each requested blog
once even when its slug is passed more than once (``3151d42``). No migration,
settings, static file, dependency or ops-control change; only the command, its
tests and docs changed.

Gated under the shared production deploy lock, held from the first check to the
end of verification: before deploy-one, all 437 tracked files of ``6d129c0``
matched on the host; the pyinfra-check table equalled the reviewed one row for
row (only ``Install ca-certificates`` may vary with the apt cache); and a
file-level rsync dry run with the deploy's arguments transferred exactly the six
changed files. Verified after the deploy: all 437 tracked files on the host
equal ``3151d42``; both units got new PIDs and kept them for 120 seconds; the
front page, the blog RSS feed and the portfolio host answered 200; the journal
of both units since the deploy holds no traceback or error; and
``manage.py regenerate_broken_renditions --help`` loads with the site ``.env``
(no repair was run).

Rollback: ``just deploy-one homepage production`` from a fresh ops-control
worktree, with ``PROJECTS_ROOT`` pointing at the parent of a clean checkout of
``cc4a88c`` (code identical to ``6d129c0``). No database step and no static
rebuild are needed.

2026-11-25 Portfolio redirects, project shortcut and command receipts
---------------------------------------------------------------------

Deployed ``6d129c0``: slashless non-GET requests on the portfolio host get a
307 redirect that keeps method and body (``da1e03e``), the ``Projekte`` menu
offers ``Neues Projekt`` to editors with add permission on a portfolio
homepage they cannot edit (``fffc7e7``), ``seed_portfolio`` prints its creation
receipt after the commit (``0630e90``), and ``update_blog_cover_image`` tracks
only its own cover and rendition uploads for rollback (``8a692f2``). No
migration, settings, static file, dependency or ops-control change. The
pyinfra-check table was the steady one, with ``Install ca-certificates``
unchanged because the host's apt cache was less than an hour old.

Verified after the deploy: sha256 of the 259 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``6d129c0``; right before deploy-one, the synced checkout held exactly the 437
files of ``6d129c0`` byte for byte; the deploy log shows the source sync,
collectstatic and both unit restarts in that order; both units got new PIDs and
stayed on them for 120 seconds; the front page, the blog RSS feed and the
portfolio host answered 200; the journal since the deploy holds no traceback.
A POST with a valid CSRF token to the slashless ``/cms/login`` on the portfolio
host answered 301 before the deploy and 307 to ``/cms/login/`` after it, while
the slashless GET ``/impressum`` stayed 301; neither request logged in.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``df1c1ab``). No database step and no static rebuild are
needed.

2026-11-25 Portfolio bootstrap lock and blog cover source staging
-----------------------------------------------------------------

Deployed ``df1c1ab``: ``seed_portfolio`` locks the Wagtail parent page before it
checks for an existing portfolio and reports a site conflict without leaving a
draft page (``39a3858``), and ``update_blog_cover_image`` stages the source once
from a bounded regular file before the publication transaction (``df1c1ab``).
Both are operator commands; the services do not call them. No migration,
settings, static file, dependency or ops-control change; the pyinfra-check table
was the steady one.

Verified after the deploy: sha256 of the 259 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``df1c1ab``; right before deploy-one, the synced checkout held exactly the 437
files of ``df1c1ab`` byte for byte; the deploy log shows the source sync,
collectstatic and both unit restarts in that order; both units got new PIDs and
stayed on them for 120 seconds; the front page, the blog RSS feed and the
portfolio host answered 200; the journal since the deploy holds no traceback.
A read-only ``manage.py shell`` probe (read-only database session with lock and
statement timeouts, caches and network blocked, writes refused, no file
written) showed the deployed cover staging accepting a regular file up to the
exact limit and refusing oversized, empty, special, directory and missing
sources, and the deployed ``seed_portfolio`` reaching its page lock by id after
reading only the categories and the default site (the lock statement itself was
not sent).

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``d9fb890``). No database step and no static rebuild are
needed.

2026-11-24 Micropub category limits and title draft
---------------------------------------------------

Deployed ``d9fb890``: the local Micropub form and the Micropub handler reject a
category batch over 50 entries or 4,096 characters before validating single
names, and the form template keeps the article title draft when switching to
Note and back. The deploy also includes the development runner changes of
``2671144`` and ``3810ef7`` (not used by the services). No migration, settings,
static file or dependency change.

The same deploy applied two infrastructure changes from ops-control main
``3181d809``: uv 0.13.9 on the host (was 0.13.6), and ``homepage.service``
with ``RuntimeDirectory=django-site/homepage`` and
``XDG_RUNTIME_DIR=/run/django-site/homepage``, so Gunicorn 26 puts its control
socket at ``/run/django-site/homepage/gunicorn.ctl`` instead of
``~/.gunicorn/``.

Verified after the deploy: sha256 of the 259 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``d9fb890``; the deploy log shows the source sync, collectstatic and both unit
restarts in that order; both units got new PIDs and stayed on them for 120
seconds; the front page, the blog RSS feed and the portfolio host answered
200; the journal since the deploy holds no traceback. A read-only
``manage.py shell`` probe (read-only database session, caches and network
blocked, writes refused) showed the deployed form and handler rejecting 51
entries and 4,097 characters without validating any name, still accepting the
exact limits, and the template engine loading the new form template. A
read-only host check showed uv 0.13.9, the runtime directory owned by
``homepage`` and the Gunicorn master listening on the new control socket.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``8e49e38``). No database step and no static rebuild are
needed. The uv and unit changes belong to ops-control and stay.

2026-11-21 Portfolio theme sync across tabs and live reduced motion
-------------------------------------------------------------------

Deployed ``8e49e38``: the theme menu script of the portfolio site
(``homepage/portfolio/static/portfolio/prototype/theme-switch.js``) follows a
theme choice made in another open tab, including the reset to System, and reads
the reduced-motion preference at every menu close. The runtime change is this
one static file; collectstatic writes the new hashed name
``theme-switch.49648f0d94ae.js`` next to the old ``theme-switch.19e947e72adf.js``,
which stays in the static directory. No Python, template, migration, settings
or environment change.

Verified after the deploy: sha256 of the 259 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``8e49e38``; the deploy log shows the source sync, collectstatic and both unit
restarts in that order; both units got new PIDs and stayed on them for 120
seconds; the front page, the blog RSS feed and the portfolio host answered
200; the journal since the deploy holds no traceback. Two read-only HTTP
checks against ``https://design.wersdoerfer.de``: the index, the legal pages
and the 9 project pages each reference exactly the new hashed script, which is
served byte-identical to the committed file plain and gzip with the immutable
cache header; headless Chromium (off-origin requests, CSP reports and any
non-GET aborted) showed a second tab following dark, system, light (before the
deploy it stayed on system) and an immediate menu close under reduced motion
(before: delayed).

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``b410c92``). No database step is needed; the deploy's
collectstatic points the pages back to the old hashed file.

2026-11-21 Profile name save and staff account directory pages
--------------------------------------------------------------

Deployed ``a8bf1c8``: the profile form at ``/users/~update/`` saves only the
display name with one update of that column for the signed-in account (404 if
the account was deleted meanwhile), so concurrent changes to other account
fields are kept; the staff directory at ``/users/`` lists 50 accounts per page
in username order and answers invalid or out-of-range page values with 404
(``README.rst``, user pages). Production has three accounts, so the directory
stays one page without navigation. No migration, no new static files and no
settings or environment change.

Verified after the deploy: sha256 of the 259 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``a8bf1c8``; both units restarted after the source sync, got new PIDs and stayed
on them for 120 seconds; the front page, the blog RSS feed and the portfolio
host answered 200; the journal since the deploy holds no traceback. A read-only
``manage.py shell`` probe (same isolation as the previous deploy, now in one
repeatable-read snapshot) called the deployed views directly: the directory
lists exactly all accounts on page 1 of 1 with a page size of 50, a page beyond
the last gives 404 and non-staff users still get 403; a profile POST, with the
update stubbed and every model save refused, ran one name-only update for the
requesting account and no model save (before the deploy the same POST reached
a full model save).

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``8d5093f``). No database step and no static rebuild are needed.

2026-11-21 Webmention section ordering
--------------------------------------

Deployed ``8d5093f``: the webmention section of post pages shows each legacy
mention type as one section after likes, reposts, replies and mentions, and
places mentions without any date last in input order instead of sorting them by
the current time (``docs/indieweb.rst``, "Displaying webmentions"). The deploy
also ships the earlier merged changes to the manually run
``regenerate_broken_renditions`` and ``convert_weeknote_links`` commands (not
run by the deploy). Production has only the four preferred mention types and no
undated verified mention, so no rendered webmention section changed. No
migration, no new static files and no settings or environment change.

Verified after the deploy: sha256 of the 259 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``8d5093f``; both units restarted after the source sync, got new PIDs and stayed
on them for 120 seconds; the front page, the blog RSS feed and the portfolio
host answered 200; the journal since the deploy holds no traceback. A read-only
``manage.py shell`` probe (same isolation as the previous deploy) rendered the
webmention section of all 18 targets with verified webmentions: same counts and
same digest before and after, and the order equals the new rule already before
the deploy. Unsaved synthetic mentions showed the old ordering before and the
new grouping and stable undated placement afterwards.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``e8d6b6d``). No database step and no static rebuild are needed.

2026-11-21 Micropub source lookup races and image database
----------------------------------------------------------

Deployed ``e8d6b6d``: a Micropub ``q=source`` lookup whose post or content type
disappears between the route lookup and the concrete page fetch gets the ordinary
missing-target response (``400 invalid_request``) instead of a server error, and
the source export fetches unresolved image IDs from the post's own database
(``homepage/micropub/README.md``; production has a single page database, so its
exported source is identical). No
migration, no new static files and no settings or environment change.

Verified after the deploy: sha256 of the 259 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``e8d6b6d``; both units restarted after the source sync, got new PIDs and stayed
on them for 120 seconds; the front page, the blog RSS feed and the portfolio
host answered 200; the journal since the deploy holds no traceback. A read-only
``manage.py shell`` probe (``PGOPTIONS`` with ``default_transaction_read_only=on``,
``python -B``, inside a rolled-back transaction, all cache aliases replaced by
process-local memory caches, file-cache and socket access refused and
self-tested) resolved the live post ``/blogs/ephes_blog/out-of-yaml/``: the
normal lookup returned the post before and after; with the content type lookup or
the concrete post fetch made to raise ``DoesNotExist`` in-process, the lookup
raised before the deploy and returned ``None`` afterwards; the source export
produced HTML with the same image count and hash before and after and read its
images through the post's database alias (``default``) afterwards.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``e81ca07``). No database step and no static rebuild are needed.

2026-11-21 favicon HEAD and single-query homepage profiles
----------------------------------------------------------

Deployed ``234da06``: ``/favicon.ico`` accepts ``HEAD`` on the main and
portfolio hosts and answers it with the same media type, length, disposition
and one-day public cache policy as ``GET`` and an empty body (before: 405 with
``Allow: GET``). The homepage at ``/`` loads both featured user records with
one query; the rendered page is unchanged. No migration, no new static files
and no settings or environment change.

Verified after the deploy: sha256 of the 259 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``234da06``; both units restarted after the source sync, got new PIDs and stayed
on them for 120 seconds; the front page, the blog RSS feed and the portfolio
host answered 200; the journal since the deploy holds no traceback. A public
probe with a unique query string per request showed ``HEAD /favicon.ico`` on
both hosts change from 405 to 200 with the ``GET`` headers, ``GET`` serving the
same 477 bytes, and the anonymous front page rendering byte-identically after
blanking the CSRF tokens and nonces, with a freshly issued CSRF token.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``313a0c0``). No database step and no static rebuild are needed.

2026-11-21 webmention publish lookup and nonfatal delivery log
--------------------------------------------------------------

Deployed ``7752b77``: the ``page_published`` webmention receiver resolves a
base page to its Post or Episode explicitly on the publishing database instead
of through ``page.specific``, and the post-commit delivery callback keeps
running later commit callbacks if both delivery and its warning log fail. On
production only the ``default`` alias holds pages, so publishing behaves as
before. No migration, no new static files and no settings or environment
change.

Verified after the deploy: sha256 of the 258 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``7752b77``; both units restarted after the source sync, got new PIDs and stayed
on them for 120 seconds; the front page, the blog RSS feed and the portfolio
host answered 200; the journal since the deploy holds no traceback. A read-only
``manage.py shell`` probe (``PGOPTIONS`` with ``default_transaction_read_only=on``,
``python -B``, inside a rolled-back transaction, sending stubbed) gave the
receiver the base ``Page`` of the live public post 801: it queued exactly one
delivery callback (removed again, never run) before and after the deploy, and
afterwards through the new resolver on ``default``. The real committed lookup
returned post 801 for its live revision and nothing for a stale one. A direct
call of the delivery callback with a failing lookup and a failing warning log
raised ``OSError`` before the deploy and returned afterwards.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``9e658f8``). No database step and no static rebuild are needed.

2026-11-20 POST-only Micropub preview and best-effort success log
-----------------------------------------------------------------

Deployed ``266b1d3``: the logged-in local Micropub preview
(``/indieweb/micropub-form/preview/``) accepts only POST; other methods get
``405`` with ``Allow: POST`` before any content conversion, anonymous requests
still redirect to login. The local Micropub form keeps its success message and
redirect if writing the success log line fails. The legacy
``scripts/prod_to_local.py`` helper (bounded SFTP prefetch, directory syncs)
runs only on a developer machine. No migration, no new static files and no
settings or environment change.

Verified after the deploy: sha256 of the 258 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``266b1d3``; both units restarted after the source sync, got new PIDs and stayed
on them for 120 seconds; the front page, the blog RSS feed and the portfolio
host answered 200. A read-only ``manage.py shell`` probe (``PGOPTIONS`` with
``default_transaction_read_only=on``, ``python -B``, inside a rolled-back
transaction, no table access) called the preview view in-process with a
``RequestFactory`` request, an in-memory logged-in stand-in user and template
rendering stubbed: a GET returned 200 with an empty conversion before the deploy
and 405 with ``Allow: POST`` and no conversion afterwards; a POST rendered the
same escaped preview before and after.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``e22de29``). No database step and no static rebuild are needed.

2026-11-20 rendition purge after commit and narrow route lookup
---------------------------------------------------------------

Deployed ``e22de29``: the Micropub route lookup (``find_page_for_url``) probes
the Wagtail page tree with only the page ID and content type and then loads the
specific page once on the site's database. ``regenerate_broken_renditions``
purges the cache of a repaired rendition only after the write transaction
commits (:doc:`media_utils`). Public page rendering, Webmention resolution and
the portfolio are unchanged. No migration, no new static files and no settings
or environment change.

Verified after the deploy: sha256 of the 258 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``e22de29``; both units restarted after the source sync, got new PIDs and stayed
on them for 120 seconds; the front page, the blog RSS feed and the portfolio
host answered 200. A read-only ``manage.py shell`` probe (``PGOPTIONS`` with
``default_transaction_read_only=on``, ``python -B``, inside a rolled-back
transaction) resolved the live blog URL and a missing path through
``find_page_for_url``: the same results before and after (the specific ``Blog``,
fully loaded, and ``None``), with the route probe query reading 29 page columns
before the deploy and 2 afterwards.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``55c7f97``). No database step and no static rebuild are needed.

2026-11-20 portfolio detail context, seed scope and rendition retry fixes
-------------------------------------------------------------------------

Deployed ``1046691``: portfolio project detail pages reuse the already loaded
menu list for the two recommendations and the project counter and check each
content block once (:doc:`portfolio_wagtail`). The operator commands changed
too: ``regenerate_broken_renditions --retry-cache-purge`` skips rendition rows
that no longer exist and lists only renewed purge failures, an ambiguous blog
slug is refused before any repair (:doc:`media_utils`), and ``seed_portfolio``
works on the requested hostname and port or default-site path. No migration, no
new static files and no settings or environment change.

Verified after the deploy: sha256 of the 258 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``1046691``; both units restarted after the source sync, got new PIDs and stayed
on them for 120 seconds; the front page, the blog RSS feed and the portfolio
host answered 200. A read-only ``manage.py shell`` probe (``PGOPTIONS`` with
``default_transaction_read_only=on``, ``python -B``, inside a rolled-back
transaction, cache purge patched out) ran a purge retry for a rendition ID that
does not exist: before the deploy it failed and asked for the same retry again,
afterwards it reported the row as skipped and completed. The portfolio index,
the two legal pages and all nine linked project pages were fetched before and
after the deploy, directly from the gunicorn origin (checked to be the restarted
``homepage.service``) and through public HTTPS: all answered 200 with identical
HTML.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``de18414``). No database step and no static rebuild are needed.

2026-11-20 weeknote links with retired categories and webmention alias guards
-----------------------------------------------------------------------------

Deployed ``af821a6``: stored weeknote links whose category is no longer a
configured choice render in a final **Other links** group instead of
disappearing, and grouping runs in one pass (:doc:`weeknote_links`). Publishing
a post whose page or ancestor has a cyclic alias chain, or an alias source that
no longer exists, now proceeds without scheduling webmention delivery instead
of failing in the ``page_published`` receiver (:doc:`indieweb`). No migration,
no new static files and no settings or environment change.

Verified after the deploy: sha256 of the 258 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``af821a6``; both units got new PIDs and stayed on them for 120 seconds; the
front page, the blog RSS feed and the portfolio host answered 200. A read-only
``manage.py shell`` probe (``PGOPTIONS`` with
``default_transaction_read_only=on``, ``python -B``, inside a rolled-back
transaction) rendered an in-memory weeknote block with one retired and one
current category: before the deploy the retired link was missing, afterwards it
appeared under **Other links**. The same probe gave an unsaved copy of the main
blog page an alias to a non-existent page ID: before the deploy the visibility
check raised ``Page.DoesNotExist``, afterwards it returned ``False``; the blog
page itself stayed public both times.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``f665dee``). No database step and no static rebuild are needed.

2026-11-20 page lookup by target host and rendition repair fences
-----------------------------------------------------------------

Deployed ``34744f6``: Micropub source queries resolve a page URL with the
URL routes of its target host, so portfolio-host URLs such as
``https://design.wersdoerfer.de/<project>/`` now find their page (:doc:`indieweb`).
``regenerate_broken_renditions`` batches post image and gallery lookups, keeps
the original rendition when its file reappears or storage cannot confirm it is
missing, and ``--retry-cache-purge`` requires the reported ``--database``
alias (:doc:`media_utils`). No migration, no new static files and no settings
or environment change.

Verified after the deploy: sha256 of the 258 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``34744f6``; both units got new PIDs and stayed on them for 120 seconds; the
front page, the blog RSS feed and the portfolio host answered 200. A read-only
``manage.py shell`` probe (inside a rolled-back transaction) of the page lookup
returned ``None`` for ``https://design.wersdoerfer.de/`` and
``https://design.wersdoerfer.de/eine-schule-wird-sichtbar/`` before the deploy,
and afterwards exactly the portfolio index page and that project page read
from the portfolio site; the main blog URL resolved to the same blog both
times. ``manage.py help regenerate_broken_renditions`` lists ``--database``.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``31c6b39``). No database step and no static rebuild are needed.

2026-11-20 CSP report shapes and portfolio copy checks
------------------------------------------------------

Deployed ``31c6b39``, which also brings ``5e23ecb`` live: ``/csp-report/``
answers 415 for other media types and 400 for a JSON root that does not match
the media type, and logs directive names, violation keywords and non-HTTP(S)
schemes only from fixed allowlists (:doc:`csp`). Webmentions are scheduled and
reloaded on the publishing database (:doc:`indieweb`). Optional portfolio copy
counts as empty when its displayed text is only whitespace or a starter
placeholder, project detail pages load teaser images only for the two
recommended projects, and the legal settings editor accepts ``<BR>`` in any
letter case (:doc:`portfolio_wagtail`). No migration, no new static files and
no settings or environment change.

Verified after the deploy: sha256 of the 258 tracked ``homepage/`` and
``config/`` sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals
``31c6b39``; both units got new PIDs and stayed on them for 120 seconds; the
front page, the blog RSS feed and the portfolio host answered 200. A report
sent as ``application/json`` got 415, and a synthetic report with an unknown
directive and scheme was logged as ``directive=other blocked=other``. The
landing page, the legal pages and all nine project pages of the portfolio host
rendered byte-identical to before the deploy (after removing nonces).

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``91850a6``). No database step and no static rebuild are needed.

2026-11-19 CSP report log scope
-------------------------------

Deployed ``17c83d1``: the ``/csp-report/`` endpoint keeps a first path segment
only for reviewed route prefixes on the request's own origin and logs every
other location as its origin (:doc:`csp`), and it stops reading a Reporting API
batch after five accepted reports. No migration, no new static files and no
settings or environment change.

Verified after the deploy: sha256 of the tracked ``homepage/`` and ``config/``
sources plus ``pyproject.toml`` and ``uv.lock`` on the host equals ``17c83d1``;
both units stayed on the same PID for 120 seconds; the front page, the blog RSS
feed and the portfolio host answered 200. A synthetic report with an unlisted
same-origin document and a ``/static/`` source was logged as
``document=https://wersdoerfer.de source=wersdoerfer.de/static/:<line>``, which
also shows that Django sees these requests as HTTPS behind Traefik.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``f201a37``). No database step and no static rebuild are needed.

2026-11-18 owner security decisions
-----------------------------------

From the 2026-11-17 audit, as recommended: ``INDIEWEB_BIND_ME_TO_USER`` is on
(:doc:`indieweb`), Wagtail's admin password reset is off
(:doc:`admin_login_throttle`), the development server binds ``127.0.0.1``
(:doc:`development`), and a report-only Content-Security-Policy with the
``/csp-report/`` endpoint is added (:doc:`csp`). No migration, no new static
files and no new required environment variable (``INDIEWEB_BIND_ME_TO_USER``
and ``CSP_REPORT_LOG_LIMIT_PER_MINUTE`` are optional overrides).

Before the deploy, a read-only check on production and staging found the
``jochen`` account's django-indieweb profile URL exactly
``https://wersdoerfer.de/jochen/``; the other accounts have no profile, and the
only IndieAuth token on each host belongs to ``jochen``. Existing tokens are not
affected by the binding.

Rollback: ``just deploy-one homepage production`` from a clean checkout of the
previous commit (``251d723``). No database step and no static rebuild are needed.

2026-11-17 allauth rate limits per client
-----------------------------------------

``config.settings.base`` sets ``ALLAUTH_TRUSTED_PROXY_COUNT`` from
``DJANGO_NUM_PROXIES`` (default ``1``). allauth's per-IP rate limits for
``/accounts/login/``, failed logins, password resets and sign-ups now count the
client address that Traefik appends to ``X-Forwarded-For``, not Traefik's own
address, which all visitors used to share. No migration, no new environment
variable; see :doc:`admin_login_throttle`. Local requests without
``X-Forwarded-For`` keep using ``REMOTE_ADDR``.

2026-11-18 Wagtail 8.1 and django-cast e0c632ad
------------------------------------------------

``uv.lock`` moves Wagtail from 8.0.1 to 8.1 (``pyproject.toml`` now allows
``>=8.1,<8.2``), django-cast ``develop`` from ``93ac6cb4`` to ``e0c632ad``
(release 0.2.68 plus the 0.2.69 version bump) and draftjs-exporter from 7.1.0
to 7.3.1, which Wagtail 8.1 requires. No other locked package changed. Neither
package adds migrations in this range: the 196 numbered migration files of the Wagtail
apps this site installs are byte-identical between the 8.0.1 and 8.1 wheels
(only Wagtail's own bundled test app, which the site does not install,
squashed its migrations), and django-cast stays
at ``cast.0094``. Deploying
the previous lock again therefore needs no database step.

Wagtail 8.1 upgrade considerations, checked for this site:

* Python 3.10 support is dropped; the site runs on Python 3.15.2.
* The internal admin API ``/cms/api/main/`` and the ``construct_admin_api``
  hook are replaced by ``/cms/api/explorer/<id>/``. This site does not use
  either; its only ``wagtail_hooks.py`` (portfolio) does not touch them.
* Pages with an ``ajax_template`` now send ``Vary: X-Requested-With``. No page
  model of this site or django-cast defines one.
* Sitemaps include all locales when ``WAGTAIL_I18N_ENABLED`` is on. It is off
  here, and the site serves no Wagtail sitemap.
* Redirects are only auto-created when live pages move or are renamed, not
  drafts (``WAGTAILREDIRECTS_AUTO_CREATE = "always"`` restores the old
  behaviour). The default is kept.
* On Django 6.1 Wagtail now sends admin mail through ``mailers.default``.
  Without ``MAILERS``, Django builds that mailer from the existing
  ``EMAIL_BACKEND`` settings, so production keeps the Mailgun backend. Moving
  to ``MAILERS`` (deprecation of the ``EMAIL_*`` settings in Django 2028) is
  separate work.

django-cast 0.2.68 upgrade actions, checked for this site: no
``cast/audio``, ``cast/video`` or ``cast/transcript`` ``confirm_delete.html``
overrides exist, so the new delete confirmation field needs no template
change. New transcript uploads need ``.json`` or ``.vtt`` extensions; existing
files are unchanged.

Local gates on Python 3.15.2 with PostgreSQL 17: the full suite ran 1178
passed and 1 failed; the failure was a timing assertion in
``homepage/tests/test_dev_runner.py`` ("Synthetic trees did not start", one
parameter case), and the whole file (50 tests, all three parameter cases of
that test included) passed in each of three consecutive runs on its own. The migration (8) and
browser (49) regressions, ``makemigrations --check``, prek and the dependency
audit passed. A database migrated and seeded with synthetic blog, podcast,
image and gallery content under the old lock migrated with "No migrations to
apply" under the new one, with an identical ``showmigrations`` and the same
responses for pages, feeds and the admin. In a browser, the admin page explorer
loaded its pages from the new ``/cms/api/explorer/<id>/`` endpoint without
JavaScript errors or missing static files.

Rollback: redeploy the previous commit with a clean static rebuild; no
database step is needed. Hold the shared deploy lock on the host for the whole
sequence (``python -m pyinfra_support.deploy_lock acquire production`` in
ops-control, export ``OPS_CONTROL_DEPLOY_LOCK=production=<token>`` so the
nested ``just deploy-one`` accepts it, release afterwards):

1. As root stop ``homepage.service`` and ``homepage-db-worker.service``.
2. As the ``homepage`` user empty ``/home/homepage/site/staticfiles`` (what
   ``collectstatic --clear`` does; it only holds collected files).
3. In ops-control run ``just deploy-one homepage production`` with
   ``PROJECTS_ROOT`` set to a directory whose ``homepage`` subdirectory is a
   clean checkout of the previous commit. Its ``collectstatic`` fills the
   empty directory from the old packages, and the deploy starts both units
   again. Check each unit with its own ``systemctl is-active``.

The deploy's plain ``collectstatic`` skips a source file that is not newer
than the collected copy. The site's virtualenv hardlinks files from the uv
cache, so the older packages carry the cache's older timestamps. Without the
clean rebuild a rollback would keep the Wagtail 8.1 and django-cast static
files, including ``cast/vite/manifest.json``, next to a ``staticfiles.json``
for the old lock. The units stay stopped until the deploy starts them, because
WhiteNoise indexes the static files at startup and fails on a file removed
under it.

The first forward deploy is not affected: Wagtail 8.1 and django-cast
``e0c632ad`` were never installed for this user, so they are unpacked into
the cache freshly and are newer than the collected files. A forward deploy
after a rollback is affected the same way (the cached 8.1 files are older
than the rebuilt 8.0.1 copies), so it needs the same sequence.

2026-11-17 django-cast develop 93ac6cb4
---------------------------------------

``uv.lock`` moves django-cast ``develop`` from ``c290ec1a`` to ``93ac6cb4``.
No other locked package changed; django-cast no longer depends on
``python-dateutil`` directly, but the package stays locked through other
dependencies. django-cast adds no migrations in this range (the schema stays at
``cast.0094``), so deploying the previous lock again needs no database step.

Upgrade actions from the django-cast release notes, checked for this site:

* Theme discovery only looks at ``<template-root>/cast/<theme>/``. The local
  themes live in ``homepage/templates/cast/<theme>/``, and cast-bootstrap5 and
  cast-vue ship theirs as ``templates/cast/<theme>/`` in their apps, so nothing
  moves. The offered theme list (bootstrap4, plain, vue, bootstrap5) is
  unchanged.
* Configured ``cast_private_media``, ``cast_public_transcripts`` and
  ``cast_voice_references`` storages now fail loudly instead of falling back.
  This site configures none of them, so the fallbacks still apply.
* Comment posting only accepts Wagtail page targets unless
  ``CAST_COMMENTS_ALLOWED_TARGET_MODELS`` opts in others. Comments here are on
  blog posts, so the setting stays unset.
* The modal facet counts view opts out of ``ATOMIC_REQUESTS`` and reads all
  groups in one snapshot. With PostgreSQL and Wagtail's default database
  search backend it keeps answering, also with a search term; other backends
  would get HTTP 503.
* Galleries are limited to 500 images. The largest gallery here has 38.
* ``cast.runner`` is removed. This site's test settings use Django's
  ``DiscoverRunner``.

Navigation without view-restricted pages, the non-zero exit codes of
``media_replace`` and ``recalc_video_posters`` and the Voxhelm credential pair
were already part of ``c290ec1a``; the release notes only list them under
upgrade actions now.

Local gates: the PostgreSQL test suite on Python 3.15.2 and 3.14.8, the
migration and browser regressions, ``makemigrations --check``, prek and the
dependency audit all passed.

2026-10-29 Python 3.15.2
------------------------

ops-control now deploys this site on Python 3.15.2 (previously 3.15.1) with uv
0.13.6, the first uv release that can install 3.15.2. The lock and application
code are unchanged, and CI tests 3.15.2 instead of 3.15.1. The interpreter is
installed by ops-control's runtime step before the normal deploy. The deploy
restarts the web and worker processes only when it syncs changed files or
dependencies; the new interpreter alone does not trigger a restart, so check
afterwards that both processes run 3.15.2 and restart them if not. Django and
Wagtail upstream support for Python 3.15 is unchanged from the 2026-10-24 note.

2026-10-24 image and JSON parser security patches
-------------------------------------------------

The follow-up lock upgrades Pillow 12.3.0 to 13.0.0 and Django REST framework
3.18.1 to 3.18.3. See :doc:`development` for the advisory links and compatibility
scope. Use the committed lock and the normal static rebuild and service restart
workflow. This application change does not provision Python or establish that
any live service has been updated; host qualification remains separate.

2026-10-24 Django and Wagtail security patches
------------------------------------------------

Django 6.1.2 and Wagtail 8.0.1 replace 6.1.1 and 8.0 in the committed lock.
No application model, settings or deployment-recipe behavior changes; all
package migration files were compared unchanged. Inspect the installed
migration plan before deployment as usual; this is an operator step, not an
automated guard added to the app. See :doc:`development` for the one-off checks
and the Python 3.15.1 upstream-support caveat.

Rebuild static files and restart the web and worker processes through the
normal ops-control workflow: Wagtail's packaged admin assets can change between
patch releases. The isolated compressed-static check passed all seven required
application manifests with no Brotli output. Shared media and existing database
data were not used by that check.

The controller's Python 3.15.1 provisioning and live rollout are separately
reviewed. An application merge alone does not mean a server was updated.
Deploying the previous lock reinstalls the older framework versions and their
security issues; do not silently undo these patches during recovery.

2026-10-21 main site fonts without layout shifts
------------------------------------------------

* The main site (blog, start page, profile pages) loads its own Saira subsets from
  ``static/fonts/`` instead of the portfolio's full variable fonts: about 39 KB upright
  and 44 KB italic per page instead of 172 KB and 202 KB. See *Main Site Fonts* in
  :doc:`development`.
* ``font-display: optional``: text no longer jumps when Saira arrives after the first
  paint (PageSpeed CLS was about 0.3 on the blog list and on post pages). On a slow first
  visit, that page view may show the system font; later pages use the cached Saira.
* No migration and no settings change; ``collectstatic`` picks up the new font files.
  Rollback: deploy the previous commit.
* Follow-up: the contour lines in the blog list's hero compute the noise field once
  per grid point instead of once per contour level. The drawing is pixel-identical,
  but takes about 6 ms instead of 50 ms on a desktop-wide hero, which removes the
  blocking time PageSpeed reported for the blog list (230 ms on its desktop run).
* Follow-up: on the blog list, post images from the second post on carry
  ``loading="lazy"`` (override of django-cast's ``cast/image/image.html``, switched on in
  ``post_body.html``). They no longer load before the first paint on phones, where they
  sat far below the screen but still counted toward PageSpeed's simulated LCP. Detail
  pages and the first post on the list load their images as before.
* Follow-up: inline code in the light theme uses ``--cast-link-on-white`` (#004c99)
  instead of the theme's ``--cast-accent`` (#0066cc). On the ``--cast-bg-alt`` code
  background the old blue reached only 4.2:1, which PageSpeed flagged as too little
  contrast; the new one reaches 6.4:1. Dark theme, code blocks and code inside links are
  unchanged.

2026-10-15 portfolio layout and typography
------------------------------------------

* Hero: the middle grid row grows with ``Moin`` on wide screens; the lead follows below,
  the hero may become taller than the screen.
* Project tiles: four columns, a two-column 1-2 pattern, or the hero projects stacked
  with the other projects in a reel — chosen by container queries on the projects area.
* Project pages: hyphenated, smaller project titles on phones, calmer wrapping of lead
  and case texts (no ``text-wrap: pretty``, limited hyphenation), optical left
  alignment of headline lines, no visible frame around the mobile back-to-top link.
* Empty texts and unchanged ``[…]`` starter placeholders in statement, challenge,
  solution, stats and testimonial are no longer rendered. This removes the placeholder
  testimonials currently visible on the live project pages.
* Migrations ``portfolio.0004_hero_tile_help_text`` and
  ``portfolio.0005_optional_case_texts`` only change help texts and block definitions;
  they run no SQL.

2026-10-15 portfolio content out of the code
--------------------------------------------

The portfolio's editorial content now lives only in the database.

* Personal data and editorial copy are removed from the portfolio's field defaults
  (``PortfolioSiteSettings``, ``PortfolioIndexPage``, ``ErrorPageSettings``) and from the
  template fallbacks; the defaults are neutral placeholders such as ``[Name]`` or empty
  values. Migration ``portfolio.0003_neutral_defaults`` only records the new defaults; it
  runs no SQL.
* ``seed_portfolio`` no longer fills services, about items and clients; it creates the
  categories and, with ``--create``, an empty portfolio page.
* Before deploying, every portfolio site must have saved ``Portfolio-Site``,
  ``Portfolio-Rechtsseiten`` and ``501-Seite`` settings. A site without saved settings
  shows the placeholders after the deploy. Saved pages and settings are unchanged.

2026-10-15 portfolio legal settings form
----------------------------------------

The Wagtail form for the portfolio's legal pages (Einstellungen → Portfolio-Rechtsseiten)
answered with a server error: its address block held ``<br>``, but Wagtail's rich-text
editor only reads the self-closing ``<br/>``. Opening a settings form creates the settings
row from the defaults, so a site whose editor tried the form already stores ``<br>``.

* The default address placeholders use ``<br/>``.
* Paragraph and address blocks of the legal copy hand stored ``<br>`` to the editor as
  ``<br/>``, so existing rows open without a data change. Saving the form stores ``<br/>``.
* Migration ``portfolio.0002_legal_copy_line_breaks`` only records the new block class;
  it runs no SQL.
* The default Datenschutz section "Cookies & Tracking" no longer claims that nothing is
  stored on the visitor's device; it now says that no third-party cookies or tracking
  services are used and only technically required data is stored (§ 25 Abs. 2 TDDDG).
  Sites that already saved their legal settings keep their own text.

2026-10-15 Python 3.15
----------------------

Production moves from Python 3.14.8 to 3.15.0. The interpreter is set in
ops-control (``wagtail_python_version`` in ``playbooks/deploy-homepage.yml``);
the ops-library ``wagtail_deploy`` role installs it with uv, rebuilds the
virtualenv when the version differs and runs ``uv sync --frozen``. Expect a
short outage while the virtualenv is rebuilt.

* ``pyproject.toml`` drops the ``brotli`` extra of ``whitenoise``. ``brotli``
  has no Python 3.15 wheel, so it would be compiled on the host. WhiteNoise
  keeps writing ``.gz`` files and serves gzip; no setting needs brotli. The
  ops-control playbook deletes the ``.br`` files left in ``staticfiles/``
  before ``collectstatic``, because WhiteNoise serves an existing ``.br``
  file without checking that it still matches the original.
* ``uv.lock`` moves pydantic to 2.14.1, pydantic-core to 2.50.1 and
  markupsafe to 3.0.4, which ship Python 3.15 wheels, and django-indieweb
  ``develop`` from ``dc6365af`` to ``c1918dc6``. No migration.
* django-indieweb answers ``413`` on the IndieAuth authorization and token
  endpoints (``/indieweb/auth/``, ``/indieweb/token/``) for bodies above
  64 KiB (``INDIEWEB_INDIEAUTH_MAX_BODY_BYTES``), for a malformed
  ``Content-Length`` and for any ``Transfer-Encoding``. Normal IndieAuth
  form posts are far below the limit. No middleware of this site reads the
  request body before those views.
* PyYAML (a development dependency through Jupyter) has no 3.15 wheel yet and
  is built from source during ``uv sync`` on the host; the host has a C
  compiler.
* CI tests on Python 3.14 and 3.15 with uv 0.13.1 (3.15.0 needs uv 0.13.0 or
  later); lint runs on 3.15.
* Django 6.1 and Wagtail 8.0 do not list Python 3.15 as supported yet. The
  699 tests pass on 3.14.8 and 3.15.0 against PostgreSQL 17.

Rollback: set ``wagtail_python_version`` back to ``"3.14.8"`` in ops-control
and deploy again; the role rebuilds the virtualenv on 3.14. The lock works on
both versions.

2026-10-14 library refresh
--------------------------

``uv.lock`` moves django-cast ``develop`` from ``5ac84fbd`` to ``704a60aa``,
django-indieweb ``develop`` from ``9726be2d`` to ``dc6365af``, cast-bootstrap5
``main`` from ``88134d96`` to ``9fba4b2d`` and django-resume ``main`` from
``195865ad`` to ``7e2fb3e8``. No other locked package changed. None of the
updates has a migration or needs a settings change.

* django-cast writes internal page links in feed item descriptions as absolute
  URLs, keeps polling a Voxhelm job through lost connections, and names a guest
  without a voice reference from the leftover diarization label.
  ``media_stale`` now skips files younger than 7 days
  (``CAST_MEDIA_STALE_MIN_AGE_DAYS``) or of unknown age and re-checks age and
  references before each deletion. Nothing here runs it on a schedule.
* django-indieweb falls back to ``GET`` when outbound Webmention discovery gets
  an error answer to ``HEAD``. Behaviour changes: a ``multipart/form-data``
  Micropub POST needs the ``create`` (or ``post``) scope and gets ``403``
  otherwise; rejected WebSub callback ``GET`` requests answer ``404``; an
  unknown ``INDIEWEB_LOG_REDACTION`` value fails closed to ``redact`` and
  passthrough logs keep 4 instead of 8 token characters. None of this affects
  this site: the Micropub handler supports only creates (``update``,
  ``delete`` and ``undelete`` are already rejected), the local Micropub form
  calls the handler directly, no WebSub subscription is configured and
  ``INDIEWEB_LOG_REDACTION`` is not set.
* cast-bootstrap5 ships a compiled German catalog and sets ``<html lang>`` from
  the active language. This site's ``cast/bootstrap5/base.html`` extends the
  theme's template, so its pages now declare the active language (``en-us``
  with the default ``LANGUAGE_CODE``) instead of ``en``.
* django-resume keeps the stored avatar on admin saves of simple plugins and
  treats an empty timeline or project item position as ``0``.

2026-10-13 library refresh
--------------------------

``uv.lock`` moves django-indieweb ``develop`` from ``c7b8da62`` to ``4022366f``,
django-cast ``develop`` from ``8205bc48`` to ``5ac84fbd`` (0.2.68 development),
django-resume ``main`` from ``6f7ae123`` to ``195865ad``, cast-bootstrap5 ``main`` from ``d0ea6879`` to ``88134d96``.
No other locked package changed. None of the updates has a migration.

A follow-up on the same day moves django-indieweb ``develop`` from ``4022366f``
to ``9726be2d``; no other locked package changed and there is no migration or
settings change. The webmention rate limit now has a fixed window that no
longer extends while a client keeps sending (see :doc:`indieweb`, *Receiving
webmentions*). The counters use a new cache key namespace, so every client
starts with a fresh allowance after the deploy.

One setting is new: ``config.settings.production`` sets
``INDIEWEB_RATE_LIMIT_TRUSTED_PROXY_HOPS`` from ``DJANGO_NUM_PROXIES`` (default
``1``), so django-indieweb rate limits count the client address that Traefik
appends to ``X-Forwarded-For`` and not Traefik's own address. Local and test
settings keep the library default ``0`` (``REMOTE_ADDR``).

**Check before deploying:** django-cast now takes the Voxhelm API base and
token as a pair from one level: the Wagtail ``Voxhelm settings`` of the site
if either field is filled, otherwise the Django settings, otherwise the
environment. A site that has only one of the two Wagtail fields filled no
longer inherits the other from the environment, and transcript generation is
disabled for it. Before the deploy, open ``Settings -> Voxhelm settings`` for
every site and make sure that either both fields are blank (deployment
credentials are used) or both are filled. Changing the API base in Wagtail now
requires re-entering the token; saving with both fields blank removes the
stored token.

* django-indieweb analyses at most two received Webmention documents at a
  time per lock directory (``INDIEWEB_WEBMENTION_PARSE_MAX_CONCURRENT``). A
  further one waits up to 1 s for a slot; after that a synchronous receive
  answers ``503`` with ``Retry-After: 1``. An already verified mention keeps
  its state; a new submission is left as a ``pending`` row. Fetching a
  source or Vouch document has a total budget of 15 s
  (``INDIEWEB_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS``); a source that sends
  its body too slowly is marked ``failed``. Relative links in a source are
  resolved against the fetched source URL, so posts on this site can mention
  each other with relative links; documents containing ``<base`` still match
  on absolute links only. All new settings stay at their defaults.
  These apply to ``/indieweb/webmention/``. The lock directory stays at its
  default below the system temporary directory. The ``wagtail_deploy`` units
  use ``PrivateTmp``, so gunicorn and the transcript worker each have their own
  directory and their own two slots.
* django-indieweb keeps the complete ``next`` URL, including the
  authorization parameters, when IndieAuth or token management redirects to
  the login page.
* django-cast leaves view-restricted pages, and pages below them, out of the
  navigation links of blog, post and feed pages, for signed-in visitors too.
  Feed descriptions are rendered with the default theme of the blog or site
  and ignore a visitor's session, query or preview theme.
* django-cast answers HTMX theme-selector requests with the plain fragment
  when a theme has no ``select_theme.html``, and ``manage.py check`` reports
  missing optional theme templates as ``cast.W002`` warnings.
  ``Transcript.rewrite_speaker_labels`` also renames generic ``Speaker N:``
  cue prefixes.
* django-resume: the inline editor and the admin textarea now show stored text
  entity-escaped, so ampersands, angle brackets and nonbreaking spaces survive
  an unchanged save. Entities stored by earlier versions are not repaired and
  show up literally (for example ``&amp;``) until edited. Length limits apply
  to the stored text. ``manage.py remove_all_resumes`` only prints a count
  unless ``--delete-all-resumes`` is given; no deploy step or scheduled job
  here runs it. Inline edits of the token requirement switch no longer return
  an error. URL imports have a total budget of 15 s, JSON Resume imports reject
  more than 64 nesting levels and files over 2 MiB, and image uploads stop
  reading at 2 MiB. The admin loads HTMX 2.0.3 with a subresource integrity
  hash.
* cast-bootstrap5 ships rebuilt bundles, so ``collectstatic`` picks up new
  hashed assets. A Podlove player that fails to load shows a message and a
  ``Retry loading player`` button instead of loading forever. The color mode
  choice applies for the rest of the page session when the browser refuses to
  store it. Search suggestions give up after 5 s and say so; submitting the
  search still works. Consecutive plain blockquotes merge only when nothing
  but whitespace separates them and they carry no attributes such as ``cite``
  or ``id``.

2026-10-12 security library refresh
-----------------------------------

``uv.lock`` moves django-indieweb ``develop`` from ``289ea25a`` to ``c7b8da62``,
django-cast ``develop`` from ``95965b91`` to ``8205bc48`` (0.2.68 development),
django-resume ``main`` from ``c9d5172f`` to ``6f7ae123``, cast-bootstrap5 ``main``
from ``4ed370aa`` to ``d0ea6879`` and cast-vue ``main`` from ``a0db14fb`` to
``0e1d408b``. No other locked package changed. None of the
updates has a migration, and no settings change is needed.

* django-indieweb parses fetched Webmention source and Vouch documents in a
  short-lived child process, ``python -m indieweb.webmention_parse_worker``,
  one per fetched document. The child limits itself to 512 MiB of address
  space and 20 s of CPU time; the receiving process ends it after 30 s. Over a
  limit the Webmention is marked ``failed`` and nothing from the document is
  stored. The ``INDIEWEB_WEBMENTION_PARSE_*`` settings stay at these defaults.
  The Webmention endpoint (``/indieweb/webmention/``) processes in the request,
  so the child is started by a gunicorn worker with the interpreter of the
  same virtualenv (``sys.executable``); the gunicorn timeout of 600 s is well
  above the 30 s limit. The ``wagtail_deploy`` units (``NoNewPrivileges``,
  ``PrivateTmp``, ``ProtectSystem=strict``) have no system call filter, memory
  limit or task limit that would stop the child or its ``setrlimit`` calls,
  and the child's temporary result files go to the private ``/tmp``. Each
  concurrent receive can start one child of up to 512 MiB. On Linux the kernel
  enforces the memory limit; the local macOS check is only a backstop, so
  after deploying to staging send one Webmention and confirm that it is
  verified and that the log has no ``source too expensive to process``
  warning.
* django-cast limits comment posting to ``CAST_COMMENTS_POST_RATE_LIMIT`` posts
  (default 20) per ``CAST_COMMENTS_POST_RATE_WINDOW`` seconds (default 600) per
  logged-in user or anonymous client address and answers further posts with
  ``429`` and ``Retry-After``. Both settings stay at their defaults. The
  client address comes from ``REST_FRAMEWORK["NUM_PROXIES"]``
  (``DJANGO_NUM_PROXIES``, default ``1``), which matches Traefik as the only
  reverse proxy; see :doc:`admin_login_throttle`. The counters live in the
  ``default`` cache, not in ``api_token_auth_throttle``.
* django-cast ``media_replace --yes`` and ``recalc_video_posters`` now exit
  non-zero when at least one item failed, and ``media_backup`` has a new
  ``--refresh-changed`` option. No deploy step or scheduled job here runs these
  commands.
* django-resume renders ``company_url``, project ``url`` and ``school_url`` only
  as ``http``, ``https`` or ``mailto`` links, removes plugin data in one
  transaction with row locks, and writes ``export_json_resume`` output
  atomically with owner-only permissions (``0600``).
* cast-bootstrap5 and cast-vue ship rebuilt bundles (gallery metadata and modal
  focus fixes; comment drafts and list state fixes), so ``collectstatic`` picks
  up new hashed assets.

The 588 tests passed on Python 3.14.8 against PostgreSQL. ``makemigrations
--check`` reported no changes.

2026-10-12 cast-bootstrap5 refresh
----------------------------------

``uv.lock`` moves cast-bootstrap5 ``main`` from ``bcd0b513`` to ``4ed370aa``. No
other locked package changed. The source conflict that kept it at ``bcd0b513``
(see the refresh note below) is resolved: cast-bootstrap5 ``main`` now takes
django-cast from the ``develop`` branch, as this project does.

The update brings the search suggestion input fixes (text composition and
modified clicks are respected) with a rebuilt search modal bundle, so
``collectstatic`` picks up a new hashed asset. It has no migrations and needs no
settings change.

2026-10-12 library refresh
--------------------------

``uv.lock`` moves django-cast ``develop`` from ``0e55a47b`` to ``95965b91``,
django-indieweb ``develop`` from ``5187311d`` to ``289ea25a`` and django-resume
``main`` from ``bcdeb44b`` to ``c9d5172f``. No other locked package changed.
cast-bootstrap5 stays at ``bcd0b513``: its ``main`` now pins django-cast to a
fixed commit in ``tool.uv.sources``, which conflicts with tracking ``develop``
here.

* django-indieweb migration ``0029_reconcile_no_scope_grants`` deletes duplicate
  no-scope tokens and auth codes before ``0030_scope_not_null`` makes the scope
  column non-null. Take a database backup before deploying.
  The ops-control deploy migrates while the previous release is still serving
  and restarts the service afterwards. The previous pin stores a no-scope grant
  as ``NULL``, so an IndieAuth authorization issued without a scope during that
  window can recreate a duplicate and make ``0030`` fail, or fail itself once
  ``0030`` has run. Do not authorize IndieAuth clients while deploying. If
  ``0030`` fails, ``0029`` is already recorded and a plain rerun skips it:
  run ``migrate indieweb 0028`` (reversing ``0029`` is a no-op), then deploy
  again so ``0029`` reconciles the new rows before ``0030``.
  A failed run can drop the pending restart, and the rerun may then see no
  source or dependency change: confirm that ``homepage.service`` and the
  transcript worker were restarted after the successful rerun, and restart them
  if they still run the previous release.
* django-cast strips EXIF GPS from new image uploads. Existing originals are not
  rewritten; ``python manage.py report_image_gps`` lists them read-only.
* django-cast restricts the Wagtail images API to staff unless
  ``CAST_PUBLIC_IMAGES_API`` is ``True``. The setting stays unset here.
* django-resume no longer lets a resume owner install JSON Resume catalog themes
  from the browser. ``DJANGO_RESUME_JSON_RESUME_ALLOW_CATALOG_THEME_INSTALL``
  stays at its default ``False`` and the deploy does not run
  ``install_json_resume_catalog_themes``: production has no theme cache, so no
  installed theme is lost, and **Preview render** / **Use render theme** answer
  403 until an operator installs themes with that command. The pinned
  ``resumed`` 7 renderer needs Node.js 24 or newer.

Conversion Service
------------------

Mediahelm, a separate service, can make the image sizes and convert the videos, so that this host does not compute them
("Converting on Another Machine" in the documentation of django-cast). It is on only if both variables are set:

* ``CAST_MEDIAHELM_API_BASE``: the address of the service
* ``CAST_MEDIAHELM_API_KEY``: the key of this site. Production, staging and every copy need a key of their own. With the
  same key, a copy of the database would fetch and delete the jobs of the original.

ops-control always writes both and leaves them empty until ``homepage_mediahelm_enabled`` is ``true`` for the host. Empty or
missing, the site makes image sizes itself, and videos stay as they were uploaded. ``manage.py check`` names what is wrong
with the values. The database worker (``homepage-db-worker``, "Transcript Worker" below) sends and fetches the files; no other queue
or worker is needed. No page waits for the service.

* **Turn it on** after the version that reads the variables has been deployed, web process and worker together.
* **While the service cannot be reached**, uploads and publishing work, and jobs wait. Visitors see the original, or a
  preview or grey area for an HEIC, and the uploaded video. The worker logs ``Images and videos wait for the service``.
* **Videos that exist already** are converted only after ``manage.py convert_videos``. Do not run it on
  staging: it takes all old videos, the nightly copy of the production database forgets the converted versions, and their
  files stay in the media bucket, which production uses, too.
* **Turn it off** with the switch and a deploy. Sizes that are missing then are made by the worker of the site after the
  first view of a page.
* **This version needs migrations** ``cast.0113`` **and** ``cast.0114``: without their columns every page of a blog answers with
  an error 500. As long as production is on an earlier version, that also concerns the nightly copy of its database on staging.
  ops-control migrates the copy before the site starts (second ``ExecStart`` of ``homepage-restore-scrub.service``).
* **Back to a version before this one** (django-cast ``c015611e``): deploy it and leave the database as it is. It runs with both
  migrations, stores and deletes media, shows the uploaded videos again and makes missing sizes itself. Its worker
  marks tasks named ``cast.conversion.look_after_jobs`` as failed, which does no harm. Do **not** run ``migrate cast 0112``
  while this version serves the site. If the tables have to go, too, stop the site and its worker first, migrate with this
  version, then deploy the earlier one. That deletes the list of open jobs.

Transcript Worker
-----------------

Voxhelm transcript generation from Wagtail admin queues completion work on the
``cast_transcripts`` Django Tasks database backend. The ops-control deploy
(``pyinfra_support/homepage.py``) enables a managed systemd worker
(``homepage-db-worker``) in addition to Gunicorn::

    uv run python manage.py db_worker --backend cast_transcripts --worker-id homepage-transcripts

The worker service uses the ``cast_transcripts`` backend alias and the stable
``homepage-transcripts`` worker id. The worker requires the ``django_tasks_db``
migrations to have been applied before it starts processing jobs.

The same worker processes received webmentions and sends the outgoing ones, one
task at a time; see *Outgoing webmentions* and *Receiving webmentions* in
:doc:`indieweb`. A stopped worker means that received webmentions stay
``pending`` and that those of published posts are not sent until it runs again.
Deploy the web process
and the worker from the same commit: a worker running older code fails the
queued task because it cannot import it.

Configuration
-------------

Environment Variables
~~~~~~~~~~~~~~~~~~~~~

The deployment creates a ``.env`` file on the server with all necessary environment variables including:

* Database credentials
* Secret keys
* Email configuration
* External service API keys

The values come from ops-control's SOPS-encrypted secrets.

.. _sentry-environment:

Sentry Environment
~~~~~~~~~~~~~~~~~~

Staging and production both run ``config.settings.production``. The Sentry SDK
tags events ``production`` whenever no environment is supplied, so staging errors
would otherwise be indistinguishable from production ones.

``DJANGO_SENTRY_ENVIRONMENT`` sets the tag explicitly and defaults to
``production`` when unset. The ops-control deploy derives it from the target
host and renders it into ``.env`` (``pyinfra_support/homepage.py``), so
staging deploys report ``environment=staging``.

.. _database-connections:

Database Connections
~~~~~~~~~~~~~~~~~~~~

``config.settings.production`` reads ``DATABASE_URL`` and adds these options to
the ``default`` database:

* ``CONN_MAX_AGE`` from ``DJANGO_CONN_MAX_AGE``, 60 seconds by default: a
  connection is reused instead of opening one per request. Django checks its
  age only at request boundaries (and ``homepage-db-worker`` in its polling
  loop), so an idle gunicorn worker keeps an older connection until its next
  request closes it. ``0`` restores a connection per request. Count one
  PostgreSQL connection per gunicorn worker and per worker process against
  ``max_connections``.
* ``CONN_HEALTH_CHECKS = True``: a kept connection is checked before its first
  use in a request, so a connection broken by an earlier PostgreSQL restart is
  replaced instead of failing the request. Requests during the restart itself
  still fail.
* ``ATOMIC_REQUESTS = False``, unlike ``config/settings/base.py`` (local
  development and tests). Requests are not wrapped in a transaction; the
  timing of Webmention delivery depends on it (:doc:`indieweb`). Switching it
  on is an owner decision. It would also undo most of the next option, because
  every 404 would roll back and psycopg then drops all prepared statements.
* ``server_side_binding`` and ``prepare_threshold`` (``POSTGRES_OPTIONS`` in
  ``config/settings/base.py``, so local development and tests use them too):
  a connection prepares a query when it runs it for the third time, and
  PostgreSQL can then keep its plan.

If a migration changes the type of a column, a process that has prepared a query on it
fails with ``cached plan must not change result type`` until it opens a new connection.
A deploy restarts the web and the worker process after it has migrated. After a migration
by hand, restart ``homepage`` and ``homepage-db-worker``. A connection pooler in front of
PostgreSQL has to support prepared statements (PgBouncer from 1.22).

``homepage/tests/test_production_database.py`` guards the values.

.. _logging:

Logging
~~~~~~~

``config.settings.production`` writes log lines to stderr, which systemd puts
into the journal of ``homepage`` and ``homepage-db-worker``. Only the root
logger has the ``console`` handler (plus ``django.db.backends`` and
``django.security.DisallowedHost``, which do not propagate). The application
loggers ``cast``, ``indieweb`` and ``homepage.micropub`` have no handler of
their own; their records propagate to root, so each line appears once.
Before 2026-12-10 they had their own handler and also propagated, so every
line appeared twice, and ``cast`` logged at ``DEBUG``.

Their threshold is ``DJANGO_APP_LOG_LEVEL`` (default ``INFO``); set it to
``DEBUG`` in ``.env`` to see django-cast's debug lines again. Loggers that
inherit the root level reach the journal from ``WARNING``; libraries that set
their own level keep it (the ``db_worker`` command, for example, logs
``django_tasks`` at ``INFO``). ``homepage/tests/test_production_logging.py``
applies the configuration in a fresh process and counts the lines.

A failed request (4xx, 5xx) appears with its status and its URL pattern instead of its path, e.g.
``Not Found: /blogs/newsletter/confirm/<str:token>/``: the links of the newsletter and of a password reset
carry their secret in the path. An address that no pattern knows is ``(no matching URL)``. The message
of an exception stays, but parts of the path with 16 or more characters are ``[Filtered]`` there. The
reason of a failed CSRF check is missing, because it can quote the referrer. This is
``homepage.core.log_format.RequestFormatter``; Sentry and the error mails do not use it. Which page
failed is in Sentry and in the :ref:`error mail <error-mails>`. In your own log calls, leave keys and addresses out.

.. _sentry-privacy:

Sentry Privacy
~~~~~~~~~~~~~~

Error reports sent to Sentry do not identify visitors or users:
``config.settings.production`` calls ``sentry_sdk.init`` with
``send_default_pii=False`` and ``max_request_body_size="never"``. Events keep
the stack trace (without local variables) and the request URL, method and
non-sensitive headers, but not client IP addresses, the logged-in user,
cookies or request bodies (form posts, JSON payloads, uploads).

These are fixed defaults, not ``.env`` settings; change them in the settings
module only after an owner decision. ``homepage/tests/test_production_sentry.py``
guards them, and also that profiling (1 % of the sampled transactions) is set
with the regular ``profiles_sample_rate`` option instead of ``_experiments``.

Timeouts of S3 and Mailgun
~~~~~~~~~~~~~~~~~~~~~~~~~~

When S3 or Mailgun does not answer, a request gives up soon. ``AWS_S3_CLIENT_CONFIG``
(``config/settings/base.py``) allows 2 seconds to connect, 10 seconds without a byte and
one retry; boto3's defaults would block a request for five minutes. The timeouts do not
limit the length of a transfer. ``ANYMAIL["REQUESTS_TIMEOUT"]``
(``config/settings/production.py``) allows 3 seconds to connect to Mailgun and 10 for its
answer. If a newsletter mail runs into that limit, its delivery is marked as failed
although Mailgun may have accepted it; look there before sending it again.

.. _error-mails:

Error Mails
~~~~~~~~~~~

On a server error, staging and production also mail the ``ADMINS``. The mail comes from
``homepage.core.error_mail.PrivateAdminEmailHandler``, which replaces Django's
handler in ``LOGGING``. It contains the time, method, path, host, view and browser,
and the type and traceback of the exception and its causes.

Everything else is left out: client addresses, cookies, other headers, form data,
the query string, the user, settings and local variables. In the path, values that
the URL pattern names ``username``, ``uidb36`` or ``uidb64`` (the user ID in password
reset links) or like a secret (``token``, ``key``) become ``[Filtered]``; a path that
matches no URL is not shown. The error message is missing too, because it can repeat
what somebody entered (PostgreSQL's ``Key (email)=(...) already exists``). Read it in
Sentry or, with the time from the mail, in the service's journal.

``homepage/tests/test_error_mail.py`` runs the production logging configuration with
Django's in-memory mail backend and sends nothing.

.. _hsts:

HSTS
~~~~

Two layers send ``Strict-Transport-Security``:

* Traefik, through the headers middleware of the ``django_site`` route in
  ops-deploy (``wagtail-route.traefik.yml.j2``, deployed by ops-control):
  ``stsSeconds: 15552000`` (180 days) and ``stsIncludeSubdomains``, without
  ``stsPreload``. This is the header visitors see while that middleware is in
  place.
* Django's ``SecurityMiddleware`` (``config.settings.production``), as the
  fallback when the site is served without that middleware.

Django defaults to the same 180 days with ``includeSubDomains`` and **without**
``preload``. The old cookiecutter value (``max-age=60`` plus ``preload``) is
gone. ``preload`` asks browsers to hard-code the domain and its subdomains as
HTTPS-only; removal from the preload list takes months, and hstspreload.org
requires ``max-age`` of at least one year anyway, so the token does nothing
useful at 180 days. ``manage.py check --deploy`` reports ``security.W021``
for this on purpose.

The settings can be overridden from ``.env``:

* ``DJANGO_SECURE_HSTS_SECONDS`` (default ``15552000``)
* ``DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS`` (default ``True``)
* ``DJANGO_SECURE_HSTS_PRELOAD`` (default ``False``)

Upgrade path to preload (owner decision): confirm every subdomain of the domain
serves HTTPS, set ``DJANGO_SECURE_HSTS_SECONDS=31536000`` and
``DJANGO_SECURE_HSTS_PRELOAD=True``, raise ``stsSeconds`` and add ``stsPreload`` in the Traefik
middleware (ops-deploy) to match, then submit the domain at
https://hstspreload.org/.

Static Files
~~~~~~~~~~~~

Static files are served using WhiteNoise in production, eliminating the need for a separate web server for static content.
