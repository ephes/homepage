Newsletter
==========

Readers can subscribe to a blog by email. The feature comes from django-cast
(``docs/features/newsletter.rst`` in django-cast): double opt-in, an
unsubscribe link in every mail, no tracking, and every post is mailed at most
once. A mail contains a short text or, with *Content of the mail* set to *The
whole post*, the whole post: audio, video and embedded content become links to
the post, and a very long post is cut with a link to the rest. This page
describes how the homepage uses it.

The newsletter is **off** until it is enabled in the Wagtail admin. While it is
off, no page shows a signup form or a link to it, the signup page answers 404 and
nothing is mailed.

What the homepage adds
----------------------

* **Weeknotes only.** The newsletter carries the weeknotes of one blog
  (``WEEKNOTES_BLOG_SLUG`` in ``homepage/core/newsletter.py``, ``ephes_blog``). A post
  counts as weeknotes when its slug starts with ``weeknotes-``. This only decides
  where forms and links appear; nothing stops an editor from mailing another post, so
  send weeknotes only: the signup form promises "nothing else".
* **Signups for that blog only.** ``core.views.newsletter_subscribe`` stands before
  django-cast's signup page. The address of any other blog leads to the signup page of the
  weeknotes and stores nothing, also when a form is sent there; while the weeknotes blog is
  unpublished or the newsletter is off, it answers 404. ``core.views.newsletter_confirm`` does the
  same with the confirmation link of an earlier signup for another blog: it confirms nothing and
  leads to the signup page of the weeknotes. The old signup is not moved to the weeknotes; it
  expires like any other, and its unsubscribe link keeps working.
* **Signup form** below the post list of that blog and at the end of its weeknotes,
  not below other posts and not on other blogs. The tag ``weeknotes_signup``
  (``homepage/core/templatetags/weeknotes_newsletter.py``) decides that; the
  Bootstrap 5, Bootstrap 4 and plain themes use it in their ``blog_list_of_posts.html``
  and ``post.html`` overrides. HTMX paging only swaps the post list, so the form is
  never repeated. The other themes put django-cast's form on the feed page of every blog, as
  the Bootstrap 5 theme does. ``form.html`` (see `Own wording`_) therefore contains the form
  for the weeknotes blog only; elsewhere it says that the posts of this blog are not mailed and
  links to the signup page of the weeknotes.
* **Links to the signup page** on the start page (Jochen's quick links) and in the
  footer of every theme (``homepage/templates/pages/_footer_links.html``). The Vue,
  React, Svelte and Web Components themes show the form on the feed page only. The React theme
  also has a sentence with a link below its lists and posts, which
  ``homepage/templates/cast/react/_subscribe.html`` words for the weeknotes.
* **Nothing while it is off.** Forms and links use ``weeknotes_signup_url``
  (``homepage/core/newsletter.py``). It is empty while the newsletter is off, when the
  blog is unpublished or has view restrictions, and on portfolio hosts: wherever the
  signup page would answer 404.
* **Latest issue.** The signup page links the newest weeknotes everybody can read.
* **Site layout for the newsletter pages.**
  ``homepage/templates/cast/<theme>/newsletter/base.html`` renders the signup,
  confirmation and unsubscribe pages in the Bootstrap 5, Vue and React layout;
  Bootstrap 4 and plain use django-cast's shell with the homepage's base template.
* **Newsletter links stay private.** Confirmation and unsubscribe URLs contain
  the subscriber's secret key. The middleware
  ``homepage.core.newsletter.newsletter_link_privacy`` handles every response
  on these paths, in every theme and also error pages such as a failed CSRF
  check:

  - it removes the analytics script, which would report the URL;
  - it sets ``Referrer-Policy: strict-origin`` (django-cast sets
    ``same-origin``), so requests and links from these pages send only the
    origin and the blog's analytics never sees the key as referrer.
    ``strict-origin`` keeps the ``Origin`` header that Django's CSRF check
    needs for the buttons.

* **Sentry** gets no keys: ``homepage.core.newsletter.scrub_newsletter_tokens``
  runs as ``before_send``
  (``config/settings/production.py``). It replaces the key in every
  ``/newsletter/confirm/<key>/`` and ``/newsletter/unsubscribe/<key>/`` with
  ``[Filtered]``, together with every other copy of that key in the event,
  and drops the query string of error events on these pages. Production sends no stack locals to
  Sentry (``include_local_variables=False``): they would hold keys and
  subscriber addresses, for example as SQL parameters. Performance
  transactions of pages with "newsletter" in the URL (public pages and
  admin) are dropped (``drop_newsletter_transactions``), because their
  template spans carry the render context.
* **Error mails** to ``ADMINS`` contain no keys and no subscriber addresses
  (:ref:`error-mails`).
* **Only a sender of its own.** ``CAST_NEWSLETTER_MAILER`` points to
  ``homepage.core.newsletter.ConfiguredSenderEmailBackend``. It hands
  newsletter mail (confirmations, test mails, mailings) to the normal email
  backend only when the ``From`` address is a *Sender* set in a site's
  Newsletter settings and is not ``DEFAULT_FROM_EMAIL``. With a blank *Sender*
  django-cast falls back to ``DEFAULT_FROM_EMAIL`` (the admin's field help
  still says so); that mail is refused, and django-cast records it as failed
  (``NewsletterSenderNotConfigured``; a test mail shows that name on the
  post's *Newsletter* page). The signup form still answers normally, so a
  visitor cannot tell.
* **Styles** for the form in ``homepage/static/css/site-overrides.css``.
* **Background sending.** ``CAST_NEWSLETTER_TASK_BACKEND = "cast_transcripts"``
  (``config/settings/base.py``) sends confirmation mails and mailings through
  the database worker that already runs for transcripts
  (``db_worker --backend cast_transcripts``, set up by ops-control). No new
  service is needed, but the worker must run the same code version as the
  site.

Before enabling it
------------------

Do these steps in this order, separately for staging and production:

1. **Sender.** Choose the sender address and add it to the mailgun-relay
   token policy of the site (``allowed_from_addresses`` in ops-control), then
   deploy mailgun-relay. Use a domain the relay signs with DKIM
   (``wersdoerfer.de``) and an address of its own, not ``DEFAULT_FROM_EMAIL``
   (``jochen-homepage@wersdoerfer.de`` in production), which the homepage
   refuses as newsletter sender. Without the relay entry the relay rejects the
   mails with 403.
2. **Privacy policy.** ``/datenschutz/`` has a newsletter section and
   ``/impressum/`` is the imprint. Both are public on staging and production
   (:doc:`legal`). What
   django-cast stores per subscriber: the address, the blog, the status
   (waiting, confirmed, blocked), a random key for the links, and the times of
   signup, of the last confirmation mail and of the confirmation, the wording of
   the signup form and of the confirmation page at these times (the proof of
   consent), and the voluntary answer to "Why did you sign up?". No IP address
   is stored; the signup limit keeps a hash of the client address in the cache
   for one hour. Unsubscribing deletes the row at once, except for blocked
   addresses (for example after a bounce): they are kept so they are not mailed
   again, and unsubscribe links do not remove them. Unconfirmed signups expire after seven days and are deleted on
   the next signup for the same blog or by ``manage.py newsletter_cleanup``,
   which a daily timer from ops-control runs on staging and production.
   While a mailing is incomplete, django-cast keeps one delivery row per
   recipient with its sending state; some of them can stay linked to a
   subscriber who was blocked in between, or remain without that link after
   an unsubscribe. The rows are deleted when the mailing is complete, and only
   the counts remain (details in django-cast's newsletter documentation,
   section "Privacy"). Mails contain no tracking links. Mails with the whole post
   load their images from the media storage (CloudFront), which then sees the
   reader's IP address; the policy has to say so.
3. **Newsletter settings** (Wagtail admin, *Settings → Newsletter settings*):
   set *Sender*, optionally *Reply-To*, *Language*, *Privacy policy URL*
   (``https://wersdoerfer.de/datenschutz/#newsletter``; the page picks the language
   by the browser, :doc:`legal`) and *Imprint URL* (``https://wersdoerfer.de/impressum/``).
   On staging use ``https://homepage.staging.django-cast.com`` instead. To mail whole weeknotes
   set *Content of the mail* to *The whole post*. Leave *Sending* on "Only when an editor presses “Send
   newsletter”".
4. **Test mail.** Check under *Settings → Sites* that the site uses port 443,
   so the links in mails start with ``https://`` and mails carry the
   ``List-Unsubscribe-Post`` header (RFC 8058 one-click unsubscribe). Enable
   the newsletter, subscribe an own address through the form on the blog
   overview, confirm it, and send a test mail of a post from the post's
   *Newsletter* page. In the received mail check:

   - ``Authentication-Results`` show DKIM and DMARC passing;
   - the headers ``List-Unsubscribe`` (with an ``https://`` link) and
     ``List-Unsubscribe-Post: List-Unsubscribe=One-Click`` are present;
   - the ``h=`` list of the ``DKIM-Signature`` contains
     ``list-unsubscribe`` and ``list-unsubscribe-post``. ops-control sets no
     ``SignHeaders`` for OpenDKIM yet; if either name is missing, add both
     there before going live, otherwise mail providers do not offer their
     unsubscribe button.

   The unsubscribe link of a test mail is a placeholder and removes nothing.
   Remove the test subscription afterwards under *Newsletter* in
   the Wagtail admin (deleting it is the same as unsubscribing).

Until all four steps are done, the newsletter stays disabled; do not send real
mail with an unapproved sender. A blank sender or ``DEFAULT_FROM_EMAIL`` sends
nothing (see "Only a sender of its own" above).

Own wording
-----------

The English texts of the form, the signup page and the confirmation (mail and pages)
are the homepage's own, in ``homepage/templates/cast/newsletter/en/``. The other texts
(newsletter mail, unsubscribing, "Please check your inbox") and all German ones come
from django-cast; the German texts speak of "a new post", so keep the newsletter
language on English (``en``, or blank). To change another text, put a template with the
same name there; the list is in django-cast's newsletter documentation, "Wording and
templates". The heading above the form is in ``_weeknotes_signup.html`` next to that
directory.

django-cast stores the text of ``form.html`` and ``confirm.html`` with every signup as
proof of consent. Both have to say what subscribers get and how often.

The newsletter setting covers the whole Wagtail site, so django-cast would take signups for
its other blogs, too; "Signups for that blog only" above prevents that.

Disabling
---------

Untick *Newsletter enabled*. The form disappears and sending stops; links in
mails that were already sent keep working, so subscribers can still confirm or
unsubscribe (except the confirmation of a signup for another blog, see "Signups for that
blog only" above).

Tests
-----

``homepage/tests/test_newsletter.py`` checks the disabled state; the form on the
weeknotes blog, below its weeknotes and on its feed page only; no signup and no confirmation for another blog;
the footer link in every theme; the link on the start page; no links for a restricted or unpublished blog or on a portfolio
host; the latest issue on the signup page; the heading language and HTMX paging; signup,
confirmation, stored wording and unsubscription with the ``cast_transcripts`` worker run
in batch mode and Django's test outbox; no mail with a blank sender or
``DEFAULT_FROM_EMAIL``; no analytics and an origin-only referrer on the Bootstrap 4 and 5
newsletter pages and on a CSRF error page at a newsletter link; and the Sentry scrubbing.
``homepage/tests/test_production_sentry.py`` checks that production installs
the scrubbers.
