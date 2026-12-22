Imprint and Privacy Policy
==========================

The main site has its own ``/impressum/`` and ``/datenschutz/``, each in German
with the English version below it (anchor ``#english``). Every theme links both
pages in the footer. The privacy policy has a newsletter section with the
anchors ``#newsletter`` (German) and ``#newsletter-en`` (English).

Which host shows what
---------------------

Both paths are handled by ``homepage.portfolio.views``:

* a site whose root page is the portfolio shows the portfolio's own legal pages
  from the CMS (:doc:`portfolio_wagtail`);
* a Wagtail page published at that path wins on every site;
* every other site shows the pages described here (``homepage.core.legal``), but
  never on a host in ``PORTFOLIO_HOSTS``. On staging the copied database names the
  production portfolio host, so staging's portfolio host answers 404 there, as
  before.

Switching the pages on and off
------------------------------

``HOMEPAGE_LEGAL_PAGES`` controls the pages and the footer links together. Off
means 404 and no links. The default is off; ``config/settings/production.py``
sets it to true only where ``DJANGO_SENTRY_ENVIRONMENT`` is ``staging``. Production
stays off until the owner has approved the texts.

To publish them on production, set it to ``True`` in
``config/settings/production.py`` and deploy. To take them back,
change it back to the staging condition and deploy again; there is no database
step. The environment variable ``DJANGO_HOMEPAGE_LEGAL_PAGES`` works only with the
local settings; staging and production ignore it.

Afterwards set *Privacy policy URL* and *Imprint URL* in the newsletter settings
(:doc:`newsletter`).

Where the texts are
-------------------

``homepage/templates/pages/``:

* ``impressum.html`` and ``datenschutz.html``: the texts;
* ``_legal_address.html`` and ``_legal_mail.html``: name, address and email, used
  by both pages and both languages;
* ``_legal_links.html``: the two footer links, included by ``_footer_links.html``, which
  all themes use and which also has the newsletter link (:doc:`newsletter`).

The Bootstrap and plain themes show the links in the site's own ``base.html`` overrides. In
the Vue and React themes the script draws the footer of the blog pages, so the
links are a second line below it (``_site_footer.html``). React's error pages
have no footer and link only to the start page.

Keeping the privacy policy true
-------------------------------

The policy describes what the site does. Change the text in the same commit as
any of these:

* error reports: ``sentry_sdk.init`` in ``config/settings/production.py`` and
  Django's error mails to ``ADMINS`` (they contain the client address, cookies
  and form data);
* analytics: the Plausible script in the ``base.html`` overrides;
* media delivery: ``AWS_S3_CUSTOM_DOMAIN`` in ``config/settings/base.py``;
* cookies: ``csrftoken`` (one year) and ``sessionid`` (14 days, only after choosing
  a theme or signing in);
* comments: they are switched off for every blog in the CMS. Switching them on
  again needs a new section about the form;
* webmentions: ``indieweb``'s models store the source page, the author and the
  text; the profile pictures are loaded from their own servers;
* embedded content: posts only link to videos and social networks. An embed block
  would load the other site. The one known exception is the notebook in the post
  ``scatter-plot-quartiles``, which loads scripts from cdnjs.cloudflare.com;
* login and form limits (``homepage/users/login_throttle.py``) and the browsers'
  security reports (:doc:`csp`);
* the newsletter: what django-cast stores (:doc:`newsletter`);
* how long servers keep logs and backups. That is set outside this repository.
