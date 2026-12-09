Newsletter
==========

Readers can subscribe to a blog by email. The feature comes from django-cast
(``docs/features/newsletter.rst`` in django-cast): double opt-in, a one-click
unsubscribe link in every mail, no tracking, and every post is mailed at most
once. This page describes how the homepage uses it.

The newsletter is **off** until it is enabled in the Wagtail admin. While it is
off, the blog overview shows no signup form, the signup page answers 404 and
nothing is mailed.

What the homepage adds
----------------------

* **Signup form on the blog overview.** The Bootstrap 5 override
  ``homepage/templates/cast/bootstrap5/blog_list_of_posts.html`` adds a
  section below the post list with django-cast's ``newsletter_signup_form``
  tag for the current blog. The section only appears while the newsletter is
  enabled. Its heading follows the newsletter language (``de``: "Neue
  Beiträge per Mail", otherwise "New posts by email"); the form text and the
  privacy link come from django-cast. HTMX paging only swaps the post list, so
  the form is never repeated. The Vue and React themes do not show the form;
  the signup page works with every theme.
* **Site layout for the newsletter pages.**
  ``homepage/templates/cast/bootstrap5/newsletter/base.html`` renders the
  signup, confirmation and unsubscribe pages in the site layout. The
  confirmation and unsubscribe URLs contain the subscriber's secret key, so
  these pages leave out the analytics script (block ``analytics`` in
  ``homepage/templates/cast/bootstrap5/base.html``).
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
   (``wersdoerfer.de``). Without this step the relay rejects the mails with 403.
2. **Privacy policy.** The site has no privacy policy page of its own yet
   (``/datenschutz/`` only exists on the portfolio host). Publish one with a
   paragraph about the newsletter (only the address is stored, double opt-in
   timestamps, no tracking, unsubscribe deletes the address) and, where
   required, an imprint.
3. **Newsletter settings** (Wagtail admin, *Settings → Newsletter settings*):
   set *Sender*, optionally *Reply-To*, *Language*, *Privacy policy URL* and
   *Imprint URL*. Leave *Sending* on "Only when an editor presses “Send
   newsletter”".
4. **Test mail.** Enable the newsletter, subscribe an own address through the
   form on the blog overview, confirm it, and send a test mail of a post from
   the post's *Newsletter* page. Check that the mail arrives and that its
   ``Authentication-Results`` show DKIM and DMARC passing. Then unsubscribe
   the address again.

Until all four steps are done, the newsletter stays disabled; do not send real
mail with an unapproved or blank sender (a blank sender falls back to
``DEFAULT_FROM_EMAIL``).

Disabling
---------

Untick *Newsletter enabled*. The form disappears and sending stops; links in
mails that were already sent keep working, so subscribers can still confirm or
unsubscribe.

Tests
-----

``homepage/tests/test_newsletter.py`` checks the disabled state, one form per
blog overview with the right signup URL for two synthetic blogs, the heading
language, HTMX paging, and signup, confirmation and unsubscription with the
``cast_transcripts`` worker run in batch mode and Django's test outbox.
