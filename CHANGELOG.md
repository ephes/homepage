# Changelog

## Unreleased

- "Post photos" keeps a click on "Publish" or "Save as draft" in Safari while photos are still uploading; it used to get
  lost. django-cast also lets a process scale only one photo at a time; that changes nothing here, because the database
  worker already does one after the other. Relocks django-cast to `d2da579f`. No migration.
- The filter by month begins with the newest month again in the Web Components theme. In the Bootstrap 5 theme it does so
  too in the search window when that was opened on a list of a single month. Relocks cast-webcomponents to `b5476db3` and
  cast-bootstrap5 to `8db43bf8`. No migration.
- A separate service can make the image sizes and convert videos, so that the web server does not compute them. It is off
  until `CAST_MEDIAHELM_API_BASE` and `CAST_MEDIAHELM_API_KEY` are set (`docs/deploy.rst`, "Conversion Service"); without them
  nothing changes. If the recording of an episode is replaced, the CMS asks whether its transcript and chapter marks still
  fit; until somebody decides, they stay public. Relocks django-cast to `001b0e0f`. Migrations `cast.0113` (a table for the
  jobs, two unused columns go) and `cast.0114` (two empty columns).
- Staging has the page "Post photos" of the CMS, which makes a post of many photos from a phone. Production keeps it
  switched off (`CAST_POST_PHOTOS`, `docs/deploy.rst`).
- "Post photos" publishes exactly what the page showed at the tap, once, and only for the account that began. Text and
  uploaded photos survive when the phone loads the page again, and photos from different time zones are in the right
  order. "Add several photos" of a gallery keeps the order when one photo has to be sent again. Pictures whose size is
  listed without a file are made again in the background. Relocks django-cast to `c015611e`. Migration `cast.0112` adds
  an empty column.
- Fixes of django-cast and the five themes. A comment that is being written survives a look at another page, and the
  page goes on from a comment that was just sent. The title in the player bar leads back to the player on the page of
  the episode without loading it again. Embedded videos keep their shape. The player fits phones that are 360 to 392
  pixels wide.
- Covers in lists and players are small WebP pictures instead of the originals. The first view of a page creates the
  sizes that are missing.
- The place a photo was taken at is also removed from XMP data and from the second picture of an HDR photo. Editors can
  upload photos as iPhones store them (HEIC).
- Feeds name documents and other links of the site with their full address, and list an episode and its alias once. No
  GUID changes.
- Relocks django-cast to `c8c78b98`, django-indieweb to `b50f2334`, cast-bootstrap5 to `ec183350`, cast-react to
  `d2495bf9`, cast-svelte to `78306dd5`, cast-vue to `dfb4539b` and cast-webcomponents to `a1d48e50`. Migrations
  `cast.0108` to `cast.0111`: help texts, an empty column and two empty tables. The conversion of videos and the
  upload of audio to Voxhelm stay off.
- An image size that is listed in the database without a file no longer leads to an error 500 of the list of posts.
- The weeknotes newsletter takes signups for the weeknotes blog only. The feed page of every other blog showed the same
  form, but whoever signed up there never got the weeknotes. These pages now link to the signup page of the weeknotes,
  and the signup address of another blog leads there. So does the confirmation link of an earlier signup for another
  blog, which confirmed a subscription that never got the weeknotes. No migration.
- A Micropub post is no longer published twice when the answer of the form got lost and the same text is sent again: the
  form shows the first post. The note above the restored text says that it may be published already. No migration.
- Choosing a theme works from the preview of another one, too: the address to come back to no longer contains
  `?theme=`, which won over the choice. Page and filters stay. No migration.
- Switching off the pages from memory (`DJANGO_GUESTCACHE=False`) no longer breaks the forms of pages that visitors have
  open. Guests can still choose a theme, and a comment form can be sent for a day (`docs/guest_pages.rst`). No migration.
- `docs/deploy.rst` says how to go back to a version whose worker does not know the image sizes of drafts.
- Takes the fixes of django-cast's own player: long transcripts scroll smoothly in Safari and no longer jump back to the
  current line while you scroll, and the buttons for the previous and next match are disabled without matches. The pages
  of this site do not use that player. Relocks django-cast to `e4180f3c`. No migration.
- The players of the React, Vue and Web Components themes tell a broken connection from the end of a recording: they say
  so, keep the position and go on from there. Safari reports both as the end. The React player goes on with the next
  audio format when a file is missing.
  Lists of posts have a page title in the Bootstrap 4 and plain themes, and the confirmation before an audio is deleted
  also names the posts whose unpublished changes use it. Relocks django-cast to `6546bb1e`, cast-react to `68872abf`,
  cast-vue to `6b7a0947` and cast-webcomponents to `9b8879d5`. No migration.
- The heading of the consent page of IndieAuth fits on a phone in the Bootstrap 5 theme. It made the page 180 pixels
  wider than the screen.
- Highlighted code is easier to read in the Bootstrap 5 theme: every color has a contrast of at least 4.5:1, in light and
  dark mode. Relocks cast-bootstrap5 to `b5713dd0`. No migration.
- The consent page of IndieAuth and the list of tokens open again in the Bootstrap 5 and Web Components themes. They
  answered with an error 500, because the title of these themes needs a Wagtail page.
- Fixes of django-cast and the themes: the players go on with the next audio format when a file is missing or
  damaged, and say so when none plays. Very long words and names no longer make pages wider than a phone. An image
  without renditions and a media storage that does not answer no longer lead to an error 500. A refused comment is
  explained next to the form. An empty list in the Bootstrap 5 theme says so. Wagtail offers the permissions for
  audio, video and transcripts per group; nobody gets access by the update. The consent page of IndieAuth works again
  in browsers; "Approve" and "Deny" ended with 403. Relocks django-cast to `66c36137`, django-indieweb to `66a579d4`,
  cast-bootstrap5 to `4b813727`, cast-vue to `b47e225b`, cast-react to `521d4ca5`, cast-svelte to `159f83b8` and
  cast-webcomponents to `09bc058e`. No migration.
- The hidden author card of a post shows the IndieWeb profile of its owner. It always fell back to the author of the
  blog and a fixed picture.
- The profile page after the login, the form for the own name and the list of users look like the rest of the site and
  have its navigation. The login no longer sends visitors to the closed sign-up.
- Blue buttons have white text (contrast 5.6 instead of 3.1). The form for Micropub posts is readable in dark mode, shows
  its messages once and says that the date is in UTC. A long author name of a Webmention no longer makes the page wider
  than a phone in the Web Components theme. The mail address on the profile page has the icon of a letter.
- `content_audit` and `regenerate_broken_renditions` read the images of galleries from
  `Post.gallery_images`, which replaces django-cast's gallery table. Needs a django-cast with
  migration `cast.0106`. To go back, run `manage.py migrate cast 0105` with the new code first.
- Fixes of django-cast: paging in the audio and video choosers, a question before unsaved choices in the transcript
  editor are lost, blank lines between chapter marks, feeds that link only transcripts that exist and give links in
  descriptions a complete address, and filters by tags with umlauts. Episode covers that cannot be made no longer
  break the overview of the Svelte and Web Components themes. Relocks django-cast from `6efc7edb` to `50a9fcaf`,
  cast-svelte to `3dd8c54a`, cast-webcomponents to `7f66d6ae` and cast-vue to `5c811161`. Migration `cast.0107` adds
  one empty column.
- Update dependencies. No migration.
- Micropub refuses replies, likes, reposts and bookmarks with 400. They appeared as ordinary posts without the link
  they refer to, a like as an empty "Untitled Post". A title made from HTML content no longer contains tags.
- The form for Micropub posts shows the input again if the login had expired when it was sent.
- Webmentions whose avatar no longer exists show the placeholder instead of a broken picture. The author link of posts
  without an owner has its full address, so that it also works in feeds.
- A post tells up to 20 linked pages per host (before: 5) and 100 in total (before: 50), and the log names the number of
  links left out.
- `/blogs/` leads to the front page; it showed "Welcome to your new Wagtail site!". `just smoke` checks the blog instead.
- Browsers keep the scripts and fonts of the themes for good; those with only the checksum of the build were asked for
  again after a minute. The portrait on the front page is 16 KB instead of 142 KB.
- The profile page names the date of the "Now" text, not today's date.
- Remove the unused Webmention resolver (`homepage/webmention_config.py`, `INDIEWEB_URL_RESOLVER`).
- Remove the storage alias `backup` (`backups/media`). Only django-cast's commands `media_backup`
  and `media_restore` copied files there, and django-cast removed them; the media files are backed
  up every night with rclone. Needs a django-cast without these commands, because older versions of
  `media_stale` and `media_replace` ask for the alias. No migration.
- The resume editor keeps what was typed when the login has expired, says so when saving fails and asks before
  unsaved input is left. Versions of a resume can be frozen and downloaded as Word and PDF files. Relocks
  django-resume from `66df5dd` to `2b4b2e2` with its extra `pdf`, which brings ReportLab, the only new package.
  Migration `django_resume.0004` adds one empty table.
- Micropub form posts keep every property in the notation with brackets, and a post that has only `content[html]` is
  refused with 400 instead of being saved empty. A Webmention from a page to itself is refused. Relocks
  django-indieweb from `7d5e999` to `849e57c`. No migration.
- Phones get the cover of a post, the picture its text begins with and the posters of videos small and from
  this site instead of CloudFront (`/page-pictures/`), in the React, Vue, Svelte and Web Components themes. One
  poster was a photo of 3 MB. Videos have their size in the page, so that the text no longer moves. Relocks
  django-cast on develop for `cast.page_pictures`. No migration and no change of the default theme.
- The Bootstrap 5 theme keeps long headings of the feed, newsletter and error pages within a phone's screen, and the
  arrow keys no longer load pictures while the gallery is closed. Relocks cast-bootstrap5 from `1348a87` to
  `83fa8d3`. No migration.
- The four themes and django-cast bring fixes from a review: the filter menus of the React theme work in Safari, the
  slider and the chapters of the Web Components theme do too, the picture view of the Vue theme no longer cuts off
  pictures on a wide screen, and in the Svelte theme a link to a moment works while another episode plays. A cover
  whose file is broken no longer stops a page. Embedded pages without a title get one. The page with the feeds names only formats that have episodes.
  No migration.
- `switch-to-git-sources` takes the Git sources from the committed `pyproject.toml`. It had pins of its own that
  were too old for this site.
- The React theme gives headings, picture links and embedded frames in old posts proper levels and names for
  screen readers.

- Offer the Web Components theme (cast-webcomponents, from a Git commit; not on PyPI) in the theme menu as
  "Web Components". Django renders its pages, there is no build step. Its templates for this site
  are in `templates/cast/webcomponents/`. No migration and no change of the default theme.

- New theme "Svelte" (cast-svelte), selectable next to the others. The default theme stays the
  same. No migration.

- The React theme has a new design, and its pages arrive complete from the server: posts, search,
  filters and comments are in the HTML and can be read without JavaScript. The imprint, privacy
  and newsletter links are part of its footer. Pins cast-react to the redesign commit.

- The Vue theme has a new design, and its pages arrive complete from the server: posts, search,
  filters, comments and the archive are in the HTML and work without JavaScript. The imprint,
  privacy and newsletter links are part of its footer. Pins cast-vue to the redesign commit.

- The preview of a draft with many new photos opens at once. The worker creates the image sizes
  in the background as soon as the draft is saved, and the open preview shows each photo when it
  is ready. A photo whose file cannot be read is marked. Relocks django-cast on develop from
  `ae59a3fc` to `9b453a27`. No migration.

- The dependency audit works again: `audit_dependencies.py` knows wagtail-guestcache, which comes
  from a subdirectory of cast_hosting, and lists it with its commit like the other Git sources.
  Any other source still stops the audit.

- The newsletter subscribers are under "Newsletter" in the menu of the editor; the longer entry was
  cut off. A new post that goes live on schedule shows the scheduled date instead of the date of
  its draft. Relocks django-cast from `b23122dd` to `ae59a3fc`. Migration `cast.0105` adds one
  empty column and changes no dates.

- The pages and feeds of the blog "Claas und Nora sagen Hallo" are declared as German and
  have German buttons, dates and player texts; before, they said they were English. Addresses
  and feed IDs stay the same, and so do all other pages (`docs/deploy.rst`, "Page Language").

- The log shows the URL pattern of a failed request instead of its path, so the secret
  part of newsletter and password reset links no longer gets into the journal
  (`docs/deploy.rst`, "Logging").

- Update sqlparse to 0.6.1 (CVE-2026-112307).

- Update django-cast on develop from `00c5075d` to `59a4c3e5` (0.2.71). The keys in the
  keyboard shortcuts of the custom audio player are readable; this site uses the Podlove
  player, which does not show them. No migration.

- PageSpeed: public pages no longer violate the report-only Content-Security-Policy, except
  for one old post with an embedded notebook. The hero lines of the blog list and the share
  links of a post are static files now; the two scripts that set the color mode early are
  allowed by their hash (`docs/csp.rst`). Relocks cast-bootstrap5 to `1348a878`.

- PageSpeed: a video with a poster loads only when it is started; the talk in the blog list
  used to start loading 240 MB. Links in the newsletter form and in webmentions are
  underlined, reposts without a date have a link text. Relocks django-cast to
  `b23122dd`. No migration.

- Update django-cast on develop from `fef9b2ee` to `00c5075d` (0.2.71). The texts around the
  audio players are translatable and included in German. They stay the same on the English
  pages. No migration.

- Update django-cast on develop from `8246f84a` to `fef9b2ee` (0.2.71). Finished feeds no
  longer pile up in the default cache, where nobody read them since the pages for guests
  come from memory. Editors who use Wagtail in German get German field names, help texts
  and messages; the windows to choose audio, video and transcripts have their tabs back.
  The public pages and feeds stay the same. Migration `cast.0104` changes labels only,
  no table.

- On the servers, the four web processes share the memory of the loaded site, and during
  a restart visitors wait for a few seconds instead of getting an error (`docs/deploy.rst`,
  "Server Processes").

- Publishing a post with many photos answers at once. The task worker creates the
  image sizes afterwards; until then the post shows the original photos
  (django-cast `8246f84a`). A post sent as a newsletter gets its image sizes before the first
  mail. No database migration is needed.

- If S3 or Mailgun does not answer, a request gives up after seconds instead of
  minutes (`docs/deploy.rst`, "Timeouts of S3 and Mailgun"). The S3 timeouts set so far
  had no effect, because django-storages does not read `AWS_S3_CLIENT_PARAMS`.

- Visitors who are not logged in get finished pages and feeds from memory
  (`wagtail-guestcache`, `docs/guest_pages.rst`). Every change of the content, also a
  comment, is visible with the next request. The link from a post back to the list now
  leads to its first page. `migrate` creates triggers in the database; the previous
  version runs with them. `DJANGO_GUESTCACHE=False` and a restart switch it off.

- Posts go online at their "Go live" time and offline at their expiry time, within about
  five minutes; so far nothing ran Wagtail's `publish_scheduled`. ops-control installs the
  timer with the site's deploy (`docs/deploy.rst`, "Scheduled Publishing").

- Update django-cast on develop from `85a6b035` to `0c4eb56c` (0.2.71). Blog pages and
  feeds need fewer database queries and less computing time. Images in blog lists and
  feeds carry their description as alternative text, as on the page of the post; before,
  it was missing there. Everything else stays the same. Two settings that django-cast no
  longer reads are gone. No database migration is needed.

- The site prepares its database queries, so PostgreSQL can keep their plans
  (`docs/deploy.rst`, "Database connections"), and the search has the index it was
  missing: on staging, a post took 46 instead of 53 ms and a search 92 instead of 175 ms.
  Migration `users.0004` creates the index; the site can read and write meanwhile.

- Update django-cast on develop from `2114a898` to `85a6b035` (0.2.71). A blog may have
  umlauts and other Unicode letters in its address; before, all its pages were server
  errors and its feeds were not found. Posts with umlauts worked already, and existing
  addresses stay the same. The editor says at the visible date that it does not delay
  publication. Migration `cast.0103` adds the empty column `Episode.external_guid`; the
  previous version runs with it.

- Update django-cast on develop from `0f93fcb2` to `2114a898` (0.2.71). A page of the
  type "Home page" (`cast.HomePage`) no longer answers with a server error, neither on
  the site nor in the editor's preview, and one with a gallery opens in the editor
  again. This site has no such page yet. No database migration is needed.

- The imprint and the privacy policy are served in one language: German if the
  browser prefers it, otherwise English (`docs/legal.rst`, "Language"). The imprint
  no longer refers to § 5 DDG. The anchor `#newsletter` now works in both languages,
  and `#newsletter-en` keeps working. The rest of the site and the portfolio's own
  legal pages are unchanged. No database migration is needed.

- Deploys no longer rebuild the search index; a daily timer does. Saved pages are
  still found at once. After an update of django-cast or Wagtail whose release notes
  ask for `update_index`, start `homepage-search-index.service` once on each host
  (`docs/deploy.rst`, "Search Index").

- Update django-cast on develop from `47a0b010` to `0f93fcb2` (0.2.71). Transcript
  pages read only the file they show from the media storage. Podcast feeds offer
  transparent podcast artwork as `podcast:image`; this site has no podcast artwork
  and no transcripts, so nothing changes for visitors. Migration `cast.0101` adds a
  column, and `cast.0102` finds no artwork to copy here.

- Update django-resume on main from `597173d` to `66df5dd`. A production deploy no
  longer copies the JSON Resume theme cache and starts npm if the themes and the
  renderer are already there in the pinned versions;
  `install_json_resume_catalog_themes --force` fetches them again
  (`docs/deploy.rst`, "JSON Resume render themes"). No database migration is needed.

- Publish the imprint (`/impressum/`) and the privacy policy (`/datenschutz/`) on
  production, with links in the footer of every theme and the right postal address
  and email. The privacy policy now says that Google receives emails to that
  address. The portfolio's own legal pages are unchanged. No database migration is
  needed.

- Error mails to the admins also filter the user ID in password reset links.

- Error mails to the admins no longer contain the client address, cookies, headers
  with credentials, form data, the query string or the user. They still name the
  time, page, view, browser and the type and traceback of the error; the error
  message itself is in Sentry and in the server log (`docs/deploy.rst`, "Error
  Mails"). The privacy policy describes the new mails. No database migration is needed.

- Update django-resume on main from `16eeeb0` to `597173d`. An imported list entry
  whose ID holds a slash is refused with a message instead of breaking the editing
  view and the admin page with a server error. Stored entries with such an ID open
  again and can be edited and deleted in the admin. Stored resumes are not changed;
  no database migration is needed.

- Prepare the newsletter for the weeknotes. While it is on, the signup form
  "Weeknotes by email, about once a week" stands below the post list of the
  weeknotes blog and at the end of its weeknotes (Bootstrap 5, Bootstrap 4 and
  plain theme), and the start page and the footer of every theme link to the
  signup page, which links the latest issue. Form, signup page and confirmation
  have their own English texts, and the newsletter pages use the site layout in the
  Vue and React themes too. Other blogs and posts no longer show the form. The
  plain theme now has the footer with imprint and privacy policy where these are
  on. The newsletter stays off, so nothing changes for visitors
  (`docs/newsletter.rst`). No database migration is needed.

- Update django-cast on develop from `1ac189dc` to `47a0b010` (0.2.71). Quotes and
  lists sent to the editor API as Markdown keep their form; `> Text` was stored as
  an empty quote and an ordinary paragraph. Micropub uses the same code and now
  splits a quote around a list, heading, rule or quote inside it, so the text after
  it stays quoted and in its place. Stored posts are not changed; no database
  migration is needed.

- Update django-cast on develop from `72097853` to `1ac189dc` (0.2.71). A client
  that changes a post through the editor API no longer removes pictures, iframes,
  tables, code in the text, anchors or the quote around a paragraph. The API shows
  such a paragraph as a placeholder that keeps it unchanged; edit it in the CMS. A
  new `<img>` in a text is refused with an error. Stored posts are not changed; no
  database migration is needed.

- Add an imprint (`/impressum/`) and a privacy policy (`/datenschutz/`) to the main
  site, in German and English, with links in the footer of every theme. The setting
  `HOMEPAGE_LEGAL_PAGES` switches them on and off (`docs/legal.rst`).
  The portfolio's own legal pages are unchanged. No database migration is needed.

- Micropub: posts written in Markdown keep their form when they are saved in the
  CMS. Quotes and lists with paragraphs inside lost their text to separate
  paragraphs, so a quote looked like the author's own words. Several paragraphs
  in a quote or list item are now separated by an empty line. Code blocks
  without a language are stored as `text`; before, the CMS refused to save such
  a post. Posts with a list item outside a list or a rule inside a quote open in
  the CMS instead of failing with a server error. Stored posts are not
  changed. No database migration is needed.

- Update django-cast on develop from `7efb967b` to `72097853` (0.2.71). The
  newsletter can mail the whole post instead of a short text (setting *Content of
  the mail*; the short text stays the default), stores the wording of the signup
  as proof of consent and asks a voluntary "Why did you sign up?" after the
  confirmation. The newsletter stays off. Migration `cast.0100` adds four columns
  and changes no rows.

- Update django-resume on main from `f25a9ba` to `16eeeb0`. Replacing the token of
  an expired CV link gives the new link its full lifetime; it was refused at once.
  Other changes to the entry still do not renew the link. Stored resumes are not
  changed; no database migration is needed.

- Update django-cast on develop from `4c74bafa` to `7efb967b` (0.2.71). After a
  contributor is renamed, transcripts of old episodes show the new name instead of
  none. No database migration is needed; run `manage.py assign_transcript_speakers`
  once for existing transcripts.

- CMS: posts with a picture inside the text open again and keep it when they are
  saved. This covers Micropub posts with a picture from another site, a GIF, a
  photo in a link or a list, and older posts with a photo; they failed with a
  server error. Old imported posts opened but lost such pictures when saved. The
  editor shows the picture as the character 🖼. Nothing is downloaded or
  converted, and stored posts are not changed. No database migration is needed.

- Update django-cast on develop from `b8768ec5` to `4c74bafa` (0.2.71). When the
  file of an audio is replaced, approved voice samples that are a time range of
  it need a new approval before they are used for speaker recognition again. No
  database migration is needed.

- Update django-resume on main from `64311f3` to `f25a9ba`. Resumes show text in
  angle brackets, such as `List<String>`, instead of dropping it; it is always
  escaped. The `headwind` theme no longer shows visitors placeholders such as
  "Some Badge", and owners can edit the badges of its timeline entries. Stored
  resumes are not changed; no database migration is needed.

- Micropub: an uploaded photo is stored as a Wagtail image and shown as an image
  block, like a photo added in the CMS. The post opens in the CMS, saving it
  keeps the photo, and the page loads it in fitting sizes. The GPS position
  stays removed. This also covers photos uploaded to the media endpoint and
  named in the post or in its HTML. An alternative text of more than 255
  characters and a damaged photo are refused. Pictures from other sites, GIF
  animations and existing posts stay as they are. No database migration is
  needed.

- Update django-cast on develop from `c5bda186` to `b8768ec5` (0.2.71). Users who
  may choose audio, video or transcripts but not add any can open the chooser
  again; it failed with a server error. The upload tab is left out for them. No
  database migration is needed.

- Update django-resume on main from `cee6f18` to `64311f3`. A JSON Resume export
  no longer contains the CV access tokens, and an import drops them, so a link to
  the original resume does not open an imported copy. Create new links for the
  copy. The cover letter in the `headwind` theme shows its first section.
  Stored resumes and links are not changed; no database migration is needed.

- Resumes: a newly uploaded image is stored without the place where it was
  taken; of its metadata only the orientation and the colour profile are kept.
  If an image is replaced or removed in the editor, production deletes its file
  once no resume uses it any more. Staging and local checkouts never delete,
  because they share the media bucket with production. Images that are already
  stored are not changed. This updates django-resume on main from `ec27001` to
  `cee6f18`; no database migration is needed.

- Update django-cast on develop from `2d6cd96f` to `c5bda186` (0.2.71). Deleting
  a user account keeps the audio and video it uploaded; they were deleted with
  it. A speaker name whose decision is taken back leaves the published
  transcript. Migration `cast.0099` lets audio and video exist without a user;
  it changes no rows.

- Update django-resume on main from `2511c61` to `ec27001`. The inline addresses
  for a single CV access token answer with a form instead of a server error; no
  page links to them. Replacing a token whose imported ID starts or ends with
  spaces now replaces it instead of adding a second one. No database migration
  is needed.

- Update django-cast on develop from `3134014e` to `2d6cd96f` (0.2.71) and
  cast-bootstrap5 from `69e65dd` to `57bd1ec`. After paging, Back or a browser
  restart no longer shows the blog without header and styles. A comment can be
  sent after the page has been open for more than two hours. Back shows the
  right page after switching from cast-vue or cast-react, and paging in a tab
  from before a switch to cast-react opens the list in that theme. No database
  migration is needed.

- Update django-resume on main from `a390659` to `2511c61`. It is restructured
  inside; resumes, editors and JSON Resume themes stay the same. Creating or
  changing a CV access token in the admin works again instead of failing with a
  server error. No database migration is needed.

- Update django-indieweb on develop from `1089ed5` to `7d5e999`. It is
  restructured inside; login, Micropub, webmentions and WebSub stay the same.
  An absurdly large webmention fetch timeout in the settings now falls back to
  the default instead of making every received webmention fail. No database
  migration is needed.

- Update django-cast on develop from `5b609cfe` to `3134014e` (0.2.71). It is
  restructured inside; pages, feeds and the API stay the same. A feed whose
  blog is deleted while it is being built answers 404 instead of 500. No
  database migration is needed.

- Webmentions: one that was set to `spam` in the admin stays hidden when its
  source sends it again. Umlauts of older source pages, which name their
  encoding only in the HTML, are kept.

- Outgoing webmentions: a linked page that cannot be reached is reported as
  failed and recorded instead of being skipped silently. Every 2xx answer of
  the other side counts as delivered.

- Micropub: sound recordings with a general MP4 signature are accepted, and
  malformed JSON is refused with HTTP 400 instead of creating a wrong or empty
  post. This and the two entries above update django-indieweb on develop from
  `305d320` to `1089ed5`; no database migration is needed.

- Publishing a post no longer waits for the servers it links to. Its
  webmentions are queued and sent by the existing background worker; publishing
  the same revision again while they wait sends them only once. No database
  migration is needed.

- Feeds no longer join the words before and after a line break, and code blocks
  keep their lines; they arrived in feed readers as one line. This updates
  django-cast on develop from `a01faab0` to `5b609cfe` (0.2.71); no database
  migration is needed.

- Micropub: a post sent as a draft (`post-status: draft`) is saved as an
  unpublished draft in the CMS instead of going live. Posts marked as private
  or unlisted, and any other unknown status or visibility, are refused with
  HTTP 400 and a message; nothing is saved, not even an uploaded photo.
  Existing posts are not changed. This updates django-indieweb on develop from
  `093b5d7` to `305d320`; no database migration is needed.

- Micropub: an uploaded photo is stored without its GPS position; rotation,
  colours and the other metadata stay. A photo that cannot be cleaned is
  refused with HTTP 415. Videos and files stored before are not changed. This
  updates django-indieweb on develop from `d5f9ddc` to `093b5d7` for the new
  setting `INDIEWEB_MEDIA_SANITIZER`; no database migration is needed.

- Micropub: posts with line breaks open in the CMS again instead of ending in
  a server error. `manage.py close_line_breaks` corrects existing posts once
  (dry run by default, with backup and restore, see `docs/indieweb.rst`).

- Micropub: fenced code blocks keep languages such as `c++`, `c#` and
  `objective-c` instead of falling apart into paragraphs.

- Outgoing webmentions name the post's address on the main site also when the
  post is published in the CMS of the portfolio host.

- Update django-cast on develop from `744f42cc` to `a01faab0` (0.2.71). An
  invisible control character in one post no longer breaks the whole feed.
  "Generate again" really transcribes again instead of returning the old text.
  Changes to a draft through the editor API reach the transcript workflow
  (glossary, guest name), and values that are too long are answered with the
  name of the field. Audio files with two chapters at the same start time can
  be uploaded. No database migration is needed.

- Update cast-bootstrap5 on main from `81144bd` to `69e65dd` and django-cast
  on develop from `813306ec` to `744f42cc` (0.2.71). After paging in a blog
  list and going Back, the picture gallery opens again instead of leaving the
  page for the JPEG, and a podcast player that was loaded appears once and
  works. A search without results keeps the chosen month, category and tag for
  the next search. The Twitter player card names the media type of the audio
  file, and long post text stays within narrow screens. No database migration
  is needed. cast-vue and cast-react stay at `v0.0.30` and `v0.0.13`.

- Update django-indieweb on develop from `47a983a` to `d5f9ddc` (0.7.1).
  Webmentions whose target was sent in another spelling of the post address
  (umlauts, a fragment, without the trailing slash) now appear and count,
  including those already stored; mentions with very long author data are kept.
  Micropub stores files sent as `photo[]`, accepts photos with alternative
  text in JSON, refuses other file fields with HTTP 400 and accepts more audio
  and video types at the media endpoint. Outgoing requests try another address
  of a host that is not reachable at the first one, and logging in with a long
  IndieAuth `state` works. The migration `indieweb.0034` widens one column; a
  rollback needs no database step.

- Update django-resume on main from `d9c40c9` (0.3.0) to `a390659` (after
  0.5.0). JSON Resume imports and exports keep the order of jobs (resumes that
  are already imported stay as they are), pasted paragraphs and lists keep
  their lines, two open "add" forms both save, resumes opened from the list
  show their own theme, and the import report names sections it does not take
  over. Import addresses with umlauts work. The first theme install after the
  update moves the theme cache to a new layout and keeps the old files. No
  database migration is needed.

- Update django-cast on develop from `b8170ee0` to `813306ec` (0.2.71). After
  the file of an image is replaced in the Wagtail admin, posts that use it
  show the new image by themselves. The existing database worker creates its
  sizes (`CAST_RENDITION_TASK_BACKEND`), so saving does not wait for them;
  before, the image stayed empty until `sync_renditions` ran or the post was
  published again. No database migration is needed.

- Update django-cast on develop from `abf84bf6` to `b8170ee0` (0.2.71). A GIF
  image appears as a still image instead of breaking the post, the blog
  overview and the feed. A contributor link that is in use shows a message in
  the form instead of HTTP 500, and drafts survive a deleted contributor. The
  editor API keeps the gallery layout, and the audio search finds tags and
  subtitles. No database migration is needed; the deploy rebuilds the search
  index.

- Lock docutils 0.23.2 (from 0.22.4), which fixes a TeX injection through image
  URIs (CVE-2026-144963) and an XSS through image alt texts (CVE-2026-144966).
  Only the docs build uses docutils; production does not install it. A uv
  override lifts the cap in Sphinx 9.1 (`docutils<0.23`), because Sphinx 9.2
  needs Python 3.13.

- After an audio or video upload the same person can upload the next file at
  once. Production lacked `CAST_MEDIA_UPLOAD_LOCK_DIR`, so a cache entry
  blocked further uploads for up to two hours (HTTP 429 in the editor API).

- The Micropub form keeps paragraphs, headings and code blocks, also in the
  preview. Browsers send CRLF line endings, which the converter did not
  recognize.

- Portfolio: a "Hochformat-Duo" block without images no longer answers HTTP 500
  when a draft is saved or previewed. The title tag and meta description from
  the Promote tab now reach the HTML title and the `description` tag.

- Links in Wagtail's notification mails are absolute URLs. They were built from
  the admin path (`cms//cms/pages/12/edit/`); `WAGTAILADMIN_PATH` now holds the
  path and `WAGTAILADMIN_BASE_URL` the address, in production `https://` and the
  first entry of `DJANGO_ALLOWED_HOSTS`.

- `convert_weeknote_links` keeps a section as rich text and warns when a list
  item has an image or a comment, but no text, before its link. That content
  was dropped without a warning.

- Update django-cast on develop from `b55e2c98` to `abf84bf6` (0.2.71). While
  the missing image sizes of a post are created, each original photo is
  loaded from S3 once instead of once per size. The first preview of a post
  with many photos no longer downloads gigabytes. No database migration is
  needed.

- Update django-cast on develop from `ba808d1c` to `b55e2c98` (0.2.71).
  A diarization probe without a file at `POST /blogs/api/editor/media/audios/`
  no longer takes the per-user upload lease and causes HTTP 429 on the
  next upload. Editors with permission to add contributors can now
  create them by slug through the API. No database migration is needed.

- Docs: `docs/deploy.rst` names the justfile's default for `OPS_CONTROL`
  (`/Users/jochen/projects/ops-control`) instead of `../ops-control`.

- Relock django-cast to develop `ba808d1c` (from `e40277d0`; no migration).
  `backfill_block_ids` skips and reports a post instead of writing ids the
  editor API would reject against an empty latest revision, or a gallery id
  that another gallery of the same body already has; it ignores stray
  top-level values and galleries of retired sections.

- Relock django-cast to develop `e40277d0` (from `e423033d`; no migration).
  Video uploads through the editor API larger than 2.5 MB no longer fail with
  HTTP 500: the upload view deep-copied the request data including the file
  Django had spooled to disk. The range also checks the ids that
  `backfill_block_ids` adds against the editor API's id scopes and makes
  django-cast's own test gate pass again.

- Relock django-cast to develop `e423033d` (from `3a59ca70`; no migration).
  It adds `manage.py backfill_block_ids`, which gives post body blocks stored
  without an id a UUID on the page and its live, latest and scheduled
  revisions, without a new revision or publication (dry run unless
  `--apply`). The range also brings the gallery id fallback of the built-in
  themes, `media_missing`, safer media backup, restore and stale cleanup,
  and the transcript editor's "Without a speaker" filter.

- Relock cast-bootstrap5 to `main` `81144bd` (from `44aece3`, via the
  short-lived hotfix pin `e087663`, now removed; the source has no pin
  again). Posts whose gallery blocks have no StreamField id, such as
  "Insel Poel" written by the editor API before it assigned ids, rendered
  `imageGalleryModal-None` in every gallery, so the thumbnails of the second
  and later galleries opened the JPEG instead of the modal. Each gallery now
  gets its own stable id and the gallery script opens its own modal; stored
  content is unchanged. The range also brings CSP nonces for the theme's
  inline scripts, feed autodiscovery in the theme head, newsletter pages in
  the theme layout with the signup form on the feed detail page, German
  translations, `noindex` on error, transcript and feed detail pages, and
  search, facet and paging fixes. The site's `cast/bootstrap5/base.html`
  empties the theme's `additionalheaders` block: `blog_feed_links` keeps
  naming the feeds, so they do not appear twice and restricted blogs and
  the portfolio host still name none.

- Add `just smoke staging|production`: it checks the deployed public pages
  under the site names. `docs/deploy.rst` lists SSH host and site name per
  host; staging's SSH host `staging.wersdoerfer.de` is no site name, and probes
  with it ended as `DisallowedHost` errors in Sentry.

- Rendition repair skips obsolete crops and detects changes to the source
  image before attaching a replacement. Width-only repairs tolerate focus edits.

- Relock django-cast to develop `3a59ca70` (from `d46a0a64`). Migration
  `cast.0097` adds `ItunesArtWork.feed_image` and makes the feed JPEG of
  existing artwork from its stored original; an artwork whose original is
  missing or unreadable keeps `feed_image` empty (logged as a warning), so
  check after the migration that every artwork has a readable JPEG and that
  the podcast feeds serve it as `image/jpeg`. It reads and writes the
  configured media storage: let the deploy run it on each host, and do not
  rehearse it with `just db-migrate` against a copy of the production
  database while the local settings point at the live bucket, since the
  rehearsal would write JPEGs there. `cast.0098` changes help text only.
  The range also brings Apple-compliant podcast feeds with the feed JPEG as
  `itunes:image`, feed eligibility in the episode editor, feed discovery tags
  in the built-in themes, overview-text fallbacks for social previews and
  newsletter teasers, the CSRF check on the theme-update API, comments
  without a stored IP address, DNS-rebinding-safe remote fetches, and new
  options of the media backup, restore, sizes and stale commands. Wagtail
  stays on 8.1.1, which the new floor allows.

- `convert_weeknote_links --slug` now requires exactly one matching weeknote across blogs before converting or publishing.

- JPEG optimization publishes the exact candidate measured by DSSIM, saving a final encoder pass.

- Add `get_video_data.py --display-size` to print square-pixel layout dimensions
  for anamorphic videos, accounting for rotation.

- JPEG optimization searches across qualities 1–100, so it can reach the DSSIM
  target far from the initial quality of 80 within the seven-trial budget.

- `update_blog_cover_image --blog-id` selects a blog by Wagtail page ID when several blogs share a slug.

- Add `content_audit --by-image` to list each missing library description or
  page-owned cover alt text once, with all affected public post IDs.

- When the first weeknote exceeds a conversion budget, `convert_weeknote_links`
  identifies the page and the byte limit to increase before retrying.

- Add `--check-only` to `regenerate_broken_renditions` to count present, missing
  and unknown rendition files per blog before a repair.

- Production log lines of `cast`, `indieweb` and `homepage.micropub` appear
  once in the journal instead of twice: the loggers lost their own console
  handler and propagate to root. They log from `INFO` (`cast` was at `DEBUG`);
  `DJANGO_APP_LOG_LEVEL` sets the level. See `docs/deploy.rst` (Logging).
- Removed dead production settings: `SENTRY_CELERY_LOGLEVEL` (no Celery) and
  `SECURE_BROWSER_XSS_FILTER` (ignored since Django 4.0; Traefik still sends
  `X-XSS-Protection`). `CACHE_MIDDLEWARE_*` stays and is commented: django-cast's
  feed cache uses the alias and key prefix.
- `just deploy-bootstrap` and `OPS_LIBRARY_PATH` are gone: ops-control deploys
  homepage with pyinfra on both hosts, and the Ansible bootstrap could no
  longer work. The deploy docs describe the pyinfra path.
- Removed the Docker-era `scripts/prod_backup.py` and the legacy
  `scripts/prod_to_local.py` helper that ran it on the host; production has no
  Docker. Use `just production-db-to-local`.
- Security relock: django-allauth 65.23.1 (rate-limit bypass through
  IPv4-mapped IPv6 addresses, rate-limit windows sharing a cache entry),
  gunicorn 27.0.1 (stricter request parsing against request smuggling) and
  psycopg 3.3.10; no other locked package changes. The dependency-lock test
  checks the allauth and gunicorn floors. See `docs/development.rst`.
- Production keeps database connections for 60 seconds
  (`DJANGO_CONN_MAX_AGE`, `0` restores one connection per request) with health
  checks, and sets `ATOMIC_REQUESTS = False` explicitly instead of losing it
  when `DATABASE_URL` replaces the database setting. Sentry profiling uses the
  regular `profiles_sample_rate` option instead of `_experiments`. See
  `docs/deploy.rst` (Database Connections).
- Wagtail 8.1.1 with seven security fixes (stored XSS through `TableBlock`,
  information disclosure when copying pages recursively, among others);
  `pyproject.toml` requires `wagtail>=8.1.1,<8.2` and a test checks the
  locked version against that floor. See `docs/development.rst`.
- `/`, `/jochen/` and `/katharina/` get a non-empty description and author and
  an Open Graph website card built from text the pages already show;
  `/katharina/` is titled "Katharina" instead of "Jochen". Blog lists get a
  website card with the blog cover as a JPEG of up to 1200x630 (django-cast's
  social rendition); when that rendition fails, the card has no image and the
  list still renders. See `docs/seo.rst`.
- The media storage (`CustomS3Boto3Storage`) moves to `homepage/core/storage.py`.
  Its old path pointed into `config.settings.local`, so the first media access
  in production imported the development settings, which switched the shared
  template options to debug. The dead `_save_content` override is gone;
  `public-read` and the fresh names for existing keys stay.
- New media objects get `Cache-Control: max-age=604800, s-maxage=604800,
  must-revalidate` through `AWS_S3_OBJECT_PARAMETERS`; the unused
  `AWS_HEADERS` is removed. Objects uploaded earlier keep their metadata.
- WhiteNoise is listed once, directly after `SecurityMiddleware`, so static
  files get `Referrer-Policy`, `Cross-Origin-Opener-Policy`, `nosniff` and the
  HTTPS redirect.
- Wagtail document uploads are limited to `WAGTAILDOCS_EXTENSIONS` (no `.html`,
  `.svg`, `.xml` or `.js`), and documents and staged bulk uploads are stored
  with a fixed `Content-Type` per extension instead of the browser's header.
  See `docs/documents.rst`.
- Add the read-only `content_audit` management command for missing image descriptions,
  cover alt text and post search descriptions. See `docs/media_utils.rst`.
- Blog lists and posts, the home page and `/jochen/` name the blog's RSS and
  Atom feeds with `<link rel="alternate">` for feed readers. Only blogs of the
  requested site without view restrictions get them, the same check as the
  feeds themselves; the portfolio host names none. See `docs/seo.rst`.
- Micropub photos keep their alternative text: `mp-photo-alt` (a list of
  strings, same position as the photo) and the JSON form `{"value", "alt"}` are
  read, and a photo without one gets an empty `alt` instead of "Photo from
  micropub". Other photo shapes are rejected with `400` instead of being
  dropped, and so is an `mp-photo-alt` that is not a list of strings after
  django-indieweb's normalization (inside a JSON `properties` envelope it must
  be an array; flat JSON and forms may send a single string). django-indieweb's
  endpoint still rejects photo objects before the handler runs, so JSON clients
  send the URL and `mp-photo-alt` for now. See `docs/indieweb.rst`.
- `manage.py test_micropub` no longer publishes a post (with webmentions)
  outside of `DEBUG` unless `--publish` is given, and a missing user or a
  failed create now ends with exit code 1 instead of 0.
- The Micropub handler's configuration drops its `media-endpoint: None` and
  TODO notes; `q=config` keeps naming django-indieweb's media endpoint, now
  covered by a test.

- Add `/sitemap.xml` on both hosts: `wersdoerfer.de` lists the live, public
  blog pages, `design.wersdoerfer.de` the portfolio pages, each with the
  Wagtail site's host. The noindex family blog, restricted pages, the
  placeholder root `/blogs/`, django-cast home pages that only redirect
  (`alias_for_page`) and paths served by Django routes are left out.
  `robots.txt` names the sitemap of the same host; with no Wagtail site for
  the request (and no default site) it names none. Follow-up pages of a blog
  list (`?page=2`) are now their own canonical page instead of pointing to
  the first page; lists with filters, searches or orderings still point to
  the unfiltered list. See `docs/seo.rst`.
- Fix a race in the development runner's shutdown on macOS: when TERM had
  already taken the whole group down, the final KILL could meet `EPERM` before
  `waitid` reported the leader's exit, so `just cleanup` or a stop signal
  ended with "Operation not permitted" and left `logs/dev.json` behind. The
  runner now waits briefly for the exit report. The cleanup test of
  `test_dev_runner.py` allows the synthetic process trees 60 seconds to start
  and fails at once with their stderr when one exits early, instead of
  "Synthetic trees did not start" after a fixed 10 seconds.
- The home page no longer loads a `via.placeholder.com` image when the
  `jochen` profile is missing; the card then shows no photo.
- Remove unused legacy files: `gulpfile.js` (its plugins were never in
  `package.json`), `.travis.yml`, `.dockerignore`, `utility/` (apt lists for
  Debian jessie and Ubuntu trusty/xenial), `getenv.sh` and the
  virtualenvwrapper hook `scripts/postactivate` that called it.

- Relock django-cast to develop `d46a0a64` (from `0ef9514f`): gallery
  signatures stay correct when two changes to the same gallery's images run
  at once on PostgreSQL (the gallery row is locked before the membership is
  read; an add that races with an image deletion or with clearing an image's
  galleries can still leave another gallery's signature stale), and the
  editor API returns stored paragraphs
  with inline media as placeholders that keep them unchanged on PATCH. The
  Voxhelm token fingerprint is now an explicit SHA-256 HMAC; a Voxhelm
  settings page opened before the deploy asks for a reload when it changes
  the token. No migration.

- Offer django-cast's email newsletter on the blog overview. A signup section
  below the post list appears only while the newsletter is enabled in the
  Wagtail site settings (off by default); restricted blogs show no form. The
  newsletter pages use the Bootstrap 5 site layout. Confirmation and
  unsubscribe URLs carry the subscriber's secret key: a middleware removes the
  analytics script from every response on them (error pages included) and
  sends only the origin as referrer. Sentry error events have the key
  replaced by `[Filtered]` and no longer carry stack locals; performance
  transactions of newsletter pages are not sent. Newsletter mail leaves only with a sender of its own set in
  the Newsletter settings, never from `DEFAULT_FROM_EMAIL`. Confirmation mails
  and mailings run on the existing `cast_transcripts` database worker.
  Activation steps (relay sender, privacy policy, test mail with DKIM and
  unsubscribe header checks) in `docs/newsletter.rst`.

- Relock django-cast to develop `0ef9514f` (0.2.71 development: newsletter,
  migration `cast.0095_newsletter`) and Django from 6.1.2 to the 6.1.4
  security release, which the new django-cast requires; the project now
  requires Django 6.1.4 or later.

- Update filelock (used by django-resume's theme cache) from 4.2.9 to 4.4.1;
  the dependency audit reported advisories fixed in 4.3.0.

- Relock django-cast to the 0.2.70 release (develop `eebb9409`, tag `0.2.70`,
  from `766c225f`). Gallery modal renditions and navigation after image
  deletions, transcript and media sync robustness, and smaller fixes; no
  migration. Rollback in `docs/deploy.rst` (2026-12-01 django-cast 0.2.70).

- Batch rendition cache-purge retry lookups on the selected database alias
  while preserving input order and per-row results.

- Repair renditions with empty stored filenames without probing storage for an
  empty key.

- Reject nonfinite numbers in complete weeknote journal frames, including
  nested extension values and overflowing exponents.

- Check the serialized weeknote recovery report against the report budget
  before staging it, including indentation and list framing.

- Remove owned, unreferenced rendition replacements when Ctrl-C interrupts
  verification or attachment. Keep committed files and cache-purge receipts.

- Bound rendition repair readback to the generated byte count plus one byte.
  Reject short or oversized streams before attaching the replacement.

- Reject excessively nested weeknote journal frames with a recovery error and
  preserve the original journal and report. A torn final frame before the
  outcome can still be skipped to recover the completed prefix.

- Refuse weeknote receipt recovery when a completed record has incorrectly
  typed progress fields. Preserve the journal and any existing report.

- Report completed rendition repairs and cache-purge retry IDs when Ctrl-C
  interrupts a post partway through its images, including renditions already
  committed in the interrupted image.

- Verify stored rendition bytes against the generated file before attaching a
  repair, including on storage backends without size metadata.

- Preserve native portrait video dimensions and swap frame axes only for an
  explicit quarter-turn. Exclude attached cover art from stream selection.

- Publish a validated JPEG atomically so an encoder failure leaves the previous
  destination intact, including in overwrite mode. Abort the search when a
  comparison tool fails or DSSIM returns no valid score.

- Use a measured JPEG quality at DSSIM convergence or at the seven-trial limit,
  and reuse a single private reference PNG throughout the search.

- Move the React theme to cast-react `v0.0.13` (from `v0.0.12`) and the Vue.js
  theme to cast-vue `v0.0.30` (from `v0.0.29`; Git tags, not on PyPI). The feed
  pages offer only feed formats that cover every episode, and linked feeds list
  only public posts. Rollback in `docs/deploy.rst` (2026-11-30 Feed
  availability and visibility fixes).

- Move the Vue.js theme to cast-vue `v0.0.29` (Git tag, not on PyPI; from
  `3f27333`). The blog's header link and feed page now say "Feeds" instead of
  "Subscribe", and the lead post's cover image no longer appears twice.
  Rollback in `docs/deploy.rst` (2026-11-29 Blog feeds label and single cover).

- Move the React theme to cast-react `v0.0.12` and the Vue.js theme to cast-vue
  `3f27333` (Git tag/commit, not on PyPI). The two themes get their own
  post-list layouts (React: show column and episode cards; Vue.js: centred
  magazine column), and configured follow links appear near the top and on
  the feeds page. Rollback in `docs/deploy.rst` (2026-11-28 Theme layouts).

- Move the React theme to cast-react `v0.0.11` and the Vue.js theme to cast-vue
  `7928378` (Git tag/commit, not on PyPI). The podcast subscribe page of both
  themes recommends the M4A feed instead of MP3 when M4A covers every episode;
  blogs without audio are unchanged. Rollback in `docs/deploy.rst` (2026-11-28
  M4A recommendation).

- Move the React theme to cast-react `v0.0.10` and the Vue.js theme to cast-vue
  `c52e95c` (Git tag/commit, not on PyPI). Both themes now offer the same
  Appearance menu in the header: the button shows the current choice and opens
  Light, Dark and System (default: follow the device). The choice is shared
  between both themes and applied before the page paints. On the Vue.js theme,
  hidden gallery dialogs no longer dim the page and block clicks. Rollback in
  `docs/deploy.rst` (2026-11-27 Appearance menu).

- Move the Vue.js theme to cast-vue `f71c75d` (from `caa1386`; Git commit,
  not on PyPI). Post titles, the header logo, the back link and the page
  buttons link to `/blogs/<blog>/...` again instead of a broken
  `/https://wersdoerfer.de/...` address. Rollback in `docs/deploy.rst`
  (2026-11-27 cast-vue f71c75d).

- Move the Vue.js theme to cast-vue `caa1386` (from `b82a2e6`; Git commit,
  not on PyPI, now pinned instead of following `main`). Readers who choose
  Vue.js get the redesigned theme: own typography and colours with light and
  dark mode, search, filters, sort and numbered pages in the post list, a
  lightweight audio player, Subscribe links and a subscribe page, and a footer
  that sits on the page background. Rollback in `docs/deploy.rst`
  (2026-11-27 cast-vue caa1386).

- Move the React theme to cast-react `v0.0.9` (from `v0.0.8`). The Month,
  Order and Site theme menus open on a solid, theme-coloured surface instead
  of the translucent system menu, with a checkmark on the current choice and
  year headings in the Month list; the expanded tag and category lists get a
  solid background. Rollback in `docs/deploy.rst` (2026-11-27 cast-react
  v0.0.9).

- Move the React theme to cast-react `v0.0.8` (from `v0.0.7`). Readers
  see a labelled "Subscribe" link in the header (written blogs: "Feeds"),
  podcast app links on the post list and episode pages, and follow links in the
  footer; the feed page becomes a subscribe page with app buttons, a copyable
  MP3 feed address, the other formats and the blog feeds. Rollback in
  `docs/deploy.rst` (2026-11-27 cast-react v0.0.8).

- Move the React theme to cast-react `v0.0.7` (from `v0.0.6`). Dropdown
  arrows sit inside the field with room to the edge in light and dark mode,
  and the footer theme switcher lines up with the header and stacks on
  phones. Rollback in `docs/deploy.rst` (2026-11-27 cast-react v0.0.7).

- Move the React theme to cast-react `v0.0.6` (from `v0.0.5`). Blog lists
  show each post's overview with a "Read more" link to the full post, and
  list rows never show a post's detail part. Rollback in `docs/deploy.rst`
  (2026-11-27 cast-react v0.0.6).

- Move the React theme to cast-react `v0.0.5` (from `v0.0.4`). The tag filter
  shows the ten most-used tags and opens the rest as a searchable A-Z index
  instead of one pill per tag; the custom date range folds below the month
  menu; list rows no longer show the cover twice; the phone header keeps its
  links on one line. Rollback in `docs/deploy.rst` (2026-11-27 cast-react v0.0.5).

- Move the React theme to cast-react `v0.0.4` (from `v0.0.3`). Tags and
  categories are ordered by post count, months are one select grouped by
  year, and the theme chooser, feed and account pages get the theme's header
  and styles instead of a bare fallback. Rollback in `docs/deploy.rst`
  (2026-11-27 cast-react v0.0.4).

- Reuse the prepared Wagtail value from the first validation pass when
  converting legacy weeknote link sections.

- Keep nested parentheses in converted weeknote source labels and preserve
  the original rich text with a warning when the source is unclosed or its
  parentheses cross a link boundary.

- Offer the React theme (cast-react `v0.0.3`, from its Git tag; not on PyPI)
  in the theme chooser next to Vue.js and Bootstrap 5. It is installed as
  `cast_react`, ships its built bundle (no Node.js build on the server) and is
  only used where a reader picks it or a blog sets it as its theme. Rollback
  in `docs/deploy.rst` (2026-11-27 React theme).

- Relock django-cast to develop `766c225f` (from `d4f29f33`), cast-bootstrap5
  to `44aece3` (from `8a11f2b`) and django-indieweb to develop `47a983a` (from
  `3faf52a`). Uncached podcast feeds no longer ask the media storage for every
  enclosure size, the "Cache file sizes" admin action keeps concurrent editor
  changes, chapter saves no longer overwrite unrelated chapters on retry,
  replaced theme-switcher controls show the current colour mode, and
  Webmentions with an out-of-range date or a `#author` link to another page
  are stored correctly. No migration; rollback in `docs/deploy.rst`
  (2026-11-27 relock).

- Keep a weeknote link section as rich text when a nonbreaking, em or other
  visible space sits directly between its list items, instead of dropping that
  space during conversion. Only HTML whitespace between items still counts as
  blank.

- Keep the order and headings of adjacent weeknote link sections when
  converting them: every converted section becomes its own structured block, so
  a Software, Articles, Software sequence no longer turns into Articles,
  Software with the second Software heading lost.

- Keep crawlers that honour `robots.txt` out of the blog index filter URLs:
  `robots.txt` now disallows the `date_facets`, `tag_facets` and
  `category_facets` query parameters, as first (`/*?tag_facets=`) or later
  (`/*?*&tag_facets=`) parameter. Filter URLs were about 40% of all requests,
  and about 45% of those came from such crawlers. Unfiltered blog indexes, their
  pagination, posts, feeds and other query parameters (such as
  `utm_tag_facets`) stay crawlable.

- Keep weeknote sections as rich text when their heading, list, items or
  primary or source links carry attributes the structured block would discard.

- Preserve escaped top-level prose, HTML comments and nonbreaking spaces when
  converting weeknotes, and keep the blank text between the heading and list of
  a section that stays rich text.

- Follow the active development log through rotation with the requested initial
  line count and a case-insensitive literal filter.

- Read only the requested development log tail and accept zero lines as an
  empty view. Reject negative line counts.

- Reject incomplete cover image staging before creating an image or updating
  the blog cover.
- Disconnect both temporary cover upload receivers if registration fails
  partway through.

- Bind weeknote scans, locks and reloads to one writer and reject routes that
  conflict with Wagtail's revision API.

- Use the rendition writer database for the entire missing-rendition repair.

- Recover complete weeknote receipt frames before a torn final frame.

- Report retained weeknote journals and known committed revisions on Ctrl-C.

- Scan legacy weeknote link headings without copying the remaining paragraph
  nodes for each lookahead.

- Keep legacy weeknote link sections with fragment targets on the heading, the
  list or its items and links, and warn while converting eligible neighboring
  sections.

- Preserve literal escaped text in weeknote link sources and descriptions
  during legacy conversion.

- Stop portfolio seeding with a retryable error if the default Wagtail site
  or its root changes while the command acquires the parent lock.

- Resolve outgoing Webmention source URLs before and after rendering using
  fresh site root paths from the publishing database.

- Relock django-cast to develop `d4f29f33` (0.2.70 development state; from
  `e0c632ad`), cast-bootstrap5 to `8a11f2b` (gallery opening fixes; from
  `b7f16729`) and django-indieweb to develop `3faf52a` (0.7.1 plus the
  unreleased 0.7.2 changes; from `7ab7a8ef`). Micropub `q=source` now rechecks
  the bearer token's identity, active owner, expiry and scope on the write
  database right before returning source content. django-indieweb adds
  migrations `indieweb.0032` and `indieweb.0033`; deploy precondition and
  rollback step in `docs/deploy.rst` (2026-11-25 relock).

- Skip outgoing Webmentions if the canonical source URL changes during
  rendering, including a site hostname change that Wagtail's cached site
  root paths do not show yet.

- Refuse to seed a portfolio beneath the default site when a non-portfolio
  child already occupies the requested slug.

- Stream rendition repair diagnostics per post and keep only counts for blog
  and invocation summaries.

- Restore the Saira generator's handlers after partial signal setup failures.
- Cap ffprobe JSON reports at 64 KiB and reap the child on refusal or timeout.

- Verify all affected Saira destinations and backups before beginning rollback.
- Preserve the Saira generation result if closing its lock fails.

- Read portfolio shell and legal settings from the selected Wagtail site's
  database alias, with unsaved defaults when that site has no settings row.
- Recommend the sole public sibling in a draft portfolio project preview.

- `CastURLResolver` resolves Cast targets and their view restrictions in the
  selected Wagtail site's database.

- `CastURLResolver` accepts canonical Cast posts and their supported public
  episode routes and rejects unknown post subpaths. django-indieweb does not
  call this resolver, so incoming Webmention handling is unchanged.

- Escape non-printable characters and cap outgoing Webmention target
  diagnostics at 256 characters.

- Recheck the live revision and Wagtail view restrictions after rendering an
  outgoing Webmention so changes during rendering can suppress delivery.

- Return a generic `502` when a Fediverse DNS lookup raises an unexpected
  exception, and release its lookup slot.

- Reject a Fediverse proxy response that completes after the deadline with a
  `504`: the elapsed time is checked after receiving upstream headers and after
  reading and closing the response stream, even if the shutdown timer runs late.

- Preserve all upstream Fediverse `Cache-Control` directives in order.

- Close the upstream Fediverse response stream when a bounded read fails.

- Scan and report each blog once per database alias and page ID during
  rendition repair. Read its posts from the same database.

- Require database autocommit before repairing renditions so an outer rollback
  cannot orphan replacement files.

- Preserve the request method and form body when redirecting slashless portfolio
  POSTs.

- Show the project creation shortcut to editors with Wagtail add permission
  on a portfolio homepage they cannot edit.

- Report portfolio page creation only after the database commits.

- Keep unrelated uploads out of blog cover rollback even when they share the
  same storage backend.

- Stage blog cover uploads from one bounded regular file before publication so
  later changes to the source cannot change the uploaded bytes.

- Serialize portfolio creation under the Wagtail parent and report a conflicting
  hostname and port without leaving a draft page behind.

- Keep the local Micropub article title draft when switching between Article and Note.

- Reject Micropub category batches over 50 entries or 4,096 characters before
  expanding the local form input or validating individual tags.

- Publish both development ownership records atomically so cleanup always reads
  a complete record during startup.

- Restore development supervisor signal handlers after an output pipe close
  failure and preserve any existing exception or nonzero child exit status.

- Respect live reduced-motion preferences when closing the portfolio theme menu.

- Synchronize the portfolio theme, checked option and switch label across open
  tabs, including resets to System.

- Paginate the staff account directory by username and keep the profile links
  on every page.

- Save only the display name from a profile edit and return 404 if the account
  disappeared before saving.

- Display each legacy webmention type in one section after the preferred types.

- Keep undated webmentions at the end of each section in input order.

- Recover weeknote receipts only from bounded regular files that stay unchanged while being read.

- Sync the weeknote receipt directory before page writes and keep the journal until report publication is durable.

- Preserve rendition repairs and later commit callbacks when a deferred cache purge and its warning both fail.

- Verify the stored replacement name and available size before attaching a repaired rendition.

- Fetch unresolved Micropub source images from the post's database for both
  live and draft content.

- Return the normal missing-target response when a Micropub source page or its
  content type disappears during URL resolution.

- Load both homepage users with one query and preserve the missing-user fallback.

- Accept HEAD on `/favicon.ico` with the same file metadata and cache policy as GET.

- Resolve the published Post or Episode on the publishing database before
  scheduling outgoing webmentions.

- Keep committed publications and later commit callbacks running if both
  webmention delivery and its warning log fail.

- Require POST for the authenticated local Micropub preview.

- Preserve the local Micropub form's redirect and success message if logging
  fails after post creation.

- Sync legacy backup publication and staging cleanup before starting restore.
  Preserve the named backup and report its path if durability is uncertain.

- Cap legacy backup SFTP prefetch at 64 requests and disable it with older
  Paramiko versions that lack a request limit.

- Probe Wagtail routes using only page identity and load the full page from the
  selected site's database.

- Purge repaired rendition cache entries after the outer transaction commits.

- Scope portfolio seeding to the requested site root or default-site path.

- Allow portfolio sites on distinct ports of the same hostname while rejecting
  an occupied hostname and port with a mismatched root.

- Reuse portfolio detail navigation for recommendations and the project counter.

- Check each project content block once when preparing case-study sections.

- Skip deleted rendition rows during cache purge retry and report only renewed
  purge failures in the next retry command.

- Refuse ambiguous blog slugs before repairing any rendition and report the
  matching Wagtail page IDs and tree paths.

- Skip outgoing webmentions when an alias source disappears during publication.

- Skip outgoing webmentions for publications with cyclic page aliases.

- Group weeknote links in one pass while preserving display order.

- Render stored weeknote links with retired categories in a final Other links group.

- Require the database alias reported by rendition repair when retrying a cache purge.

- Keep the original rendition link when the file reappears or storage cannot
  confirm it is still absent during repair.

- Fetch post and gallery image relationships in batches during rendition repair.

- Resolve Wagtail page URLs using the target host’s portfolio or main URL routes.

- Open legal settings in Draftail when stored text contains uppercase or mixed-case
  HTML line breaks.

- Limit portfolio detail pages' teaser image and rendition loads to their
  recommendations.

- Use the base portfolio static URL in debug mode if an asset source disappears
  during a local rebuild.

- Hide optional portfolio rich-text blocks containing only encoded whitespace
  or starter placeholders, and treat plain-text fields literally.

- Reload the live Webmention post and check its access restrictions on the
  publishing database.
- Schedule Webmention delivery on the publishing database so a rollback on
  that connection discards the delivery.
- Log only allowlisted CSP directive names, violation keywords and non-HTTP(S)
  schemes, grouping unknown names under `other`.
- Validate CSP report body shapes against their browser media types before
  logging, while accepting empty Reporting API batches.
- Limit CSP report logs to reviewed same-origin route prefixes and show only
  origins for other HTTP(S) locations.
- Stop scanning Reporting API batches after the first five supported CSP reports.

- Security (owner decisions from the 2026-11-17 audit): IndieAuth sign-ins may
  only claim the logged-in account's own profile URL
  (`INDIEWEB_BIND_ME_TO_USER`, on by default), so no other account can sign in
  elsewhere as `https://wersdoerfer.de/jochen/`. Wagtail's unthrottled admin
  password reset (`/cms/password_reset/`) is off; allauth's rate-limited reset
  stays. The development server binds `127.0.0.1` (opt in with
  `DJANGO_RUNSERVER_ADDR`) and local `ALLOWED_HOSTS` default to local names.
  A first `Content-Security-Policy-Report-Only` policy reports violations to
  `/csp-report/`, which logs bounded, query-free lines (docs/csp.rst).

- Upgrade Wagtail 8.0.1 to 8.1 (range `>=8.1,<8.2`) and relock django-cast to
  develop e0c632ad (release 0.2.68 plus the 0.2.69 version bump; from
  93ac6cb4), which carries the Wagtail 8 hook order and media chooser fixes.
  draftjs-exporter moves to 7.3.1 with Wagtail. Neither Wagtail nor django-cast
  adds migrations in this range.

- Key allauth's per-IP rate limits (login, failed login, password reset,
  signup) on the client address Traefik appends to `X-Forwarded-For`
  (`ALLAUTH_TRUSTED_PROXY_COUNT`, following `DJANGO_NUM_PROXIES`). Previously
  all visitors shared the proxy's address, so one client could get
  `/accounts/login/` refused with 429 for everybody.

- Escape Micropub location labels as literal text in publication and preview,
  preserving tags and entities as supplied through source queries. Keep the
  generated map link and sanitizer; existing posts are unchanged.

- Admit zero-valued Micropub coordinates and validate finite decimal latitude/
  longitude ranges (at most 32 characters, exponent within ±32) before publication; reject malformed locations without
  partial writes. Build map URLs with standard URL encoding and share validation
  with optional preview locations, render coordinates in fixed-point notation
  and skip blank plain location labels. Existing posts are unchanged.

- Preserve exact source whitespace in Micropub plain-text fenced code through
  publication, preview and source queries; existing posts are unchanged.

- Append and fsync one weeknote receipt frame per completed page, then serialize
  the final JSON array once. Retain private journals and committed IDs on failures;
  recover validated checkpoints without replay and refuse incomplete frames.

- Bound weeknote conversion inventories by post, stored-body and receipt budgets;
  traverse uncached page IDs with explicit partial-run continuation and exact
  committed revision receipts. Guard hydration again during conflict checks.

- Check shared images only once per rendition repair invocation, including
  direct/gallery overlap across posts and blogs; count each repair or incomplete
  outcome once and report the number of unique images checked.

- Retain committed cover and social rendition files when a post-commit callback
  fails; report blog/image/revision IDs and pending callback recovery without
  repeating publication. Cover import now requires its own commit boundary.

- Bound legacy SSH command output and transport deadlines (download deadline scaled
  with the backup size, prefetching kept), require one successful backup announcement
  and a complete verified gzip download, close all transports before publication and
  preserve existing backups through private no-clobber staging.

- Make the legacy transfer helper inert on import, use literal Docker arguments,
  propagate process failures and delegate local SQL publication to the maintained
  restore with explicit existing-database replacement consent, checked before any
  transfer or Docker step.

- Stage and validate the complete Saira font/license/CSS set before publication,
  roll back handled failures (including Ctrl-C, SIGTERM and SIGHUP) and retain
  git-ignored recovery backups if rollback fails or is interrupted.
- Serialize Saira generation with a stable local lock and refuse changed source,
  license, stylesheet or output generations; preserve CSS outside the markers.

- Relock django-cast to develop 93ac6cb4 (from c290ec1a): transcript version
  admission, blog cache snapshots, public render and comment-target boundaries,
  regeneration consent, atomic glossary imports, configured-storage failures
  without silent fallback, preserved facet queries and bounded theme discovery.
  No new migrations.

- Limit development logs to a 5 MiB active file and two rotated backups (15 MiB
  total), preserving UTF-8 boundaries and the latest output.

- Stream development output in fixed byte chunks with incremental UTF-8 decoding
  and bounded colour-sequence carry, including large unterminated lines.

- Admit the stable development lock without truncation or symlink traversal,
  reject hardlinks/special files and fence its named inode after locking.

- Reserve the development supervisor's group identity until bounded TERM/KILL
  retirement completes, including resistant descendants of exited leaders;
  retain ownership evidence when retirement cannot be confirmed. The TERM grace
  stays ten seconds; on macOS the runner needs Python 3.13 or newer
  (`os.waitid`) and refuses older interpreters before starting services.

- Validate portfolio half-float filtering and framebuffer completeness, bound hero
  surfaces by device dimensions and pixel budget, and show terminal readable
  fallback on WebGL context loss while releasing allocated resources.
- Retire settled cursor frames and fence pending handwriting font completion by
  the live motion preference and startup generation. Reduced motion immediately
  restores plain about text and cancels its queued animation work.
- Resync reel overflow and ARIA state after intrinsic content changes, and bind
  dragging to one pointer through cancellation and capture loss.
- Bound optional about-line animation work without limiting editorial content;
  retire stale navigation focus/scroll flights on conflicting menu actions.

- Refresh Soup Sieve 2.10 to 4.1 (CVE-2026-126190 and related selector DoS
  advisories) and notebook-only Tornado 6.6 to 6.6.1 (CVE-2026-126347).
  Beautiful Soup 4.15.0 remains compatible. Document-level CSS selectors now
  skip inert HTML template contents; select on the template to inspect them.

- Vary fediverse discovery proxy responses on Accept and preserve upstream
  wildcard variation so caches cannot reuse negotiated or uncacheable responses.
- Keep fediverse gateway warnings and transport exceptions free of raw upstream
  error details, retaining route/category diagnostics and admin-mail suppression.

- Report rendition cache purge failures separately from committed repairs and
  add a cache-only retry by rendition ID.
- Stage and atomically publish weeknote conversion reports, retaining recovery
  receipts and completed revision identities on handled failures. Published
  reports keep the umask-derived mode or the mode of the report they replace.

- Give cover uploads operation-specific names and compensate only storage with
  a proven exclusive-create contract; retain uncertain names with recovery diagnostics.
- Fence rendition repair attachment against current row identity and compensate
  losing repair output instead of overwriting a concurrent replacement.

- Reload and lock cover publication state, refuse competing drafts, and require
  the social rendition before committing a cover change.

- Convert historical portfolio live/latest conclusions independently and stream
  page hydration in forward and reverse migration passes, retaining rollback preflight.

- Serialize shared file-cache login failure updates without losing concurrent
  attempts; preserve existing lockouts and sliding windows.
- Reserve client and normalized-username login capacity during authentication,
  releasing it on success, refusal and exceptions, with a five-minute crash lease.
- Recheck Micropub target identity, liveness, slug ambiguity and fresh Wagtail
  publication permissions after waiting for the parent-row lock.
- Add a channel-discovery query-scaling oracle covering inherited permissions,
  denied branches, inactive users, superusers, drafts and ambiguous slugs; the
  supported Wagtail cache already keeps SQL bounded.
