Content Security Policy (report-only)
=====================================

Every HTML response carries a ``Content-Security-Policy-Report-Only`` header
built by Django's ``ContentSecurityPolicyMiddleware`` from
``SECURE_CSP_REPORT_ONLY`` in ``config/settings/base.py``. It applies to the
main site and to the portfolio host. For this site-wide policy browsers **block
nothing**; they report what it would block. The site sets no enforcing policy of
its own (``SECURE_CSP`` stays empty). Views that already send their own
enforcing ``Content-Security-Policy`` header keep it, for example
django-indieweb's IndieAuth consent and token management pages and
django-resume's JSON Resume theme pages. The middleware does not
overwrite a header a view has set. Static files served by WhiteNoise get no CSP
header.

The first policy:

* ``default-src 'self'``, ``object-src 'none'``, ``base-uri 'self'``,
  ``form-action 'self'``;
* ``frame-ancestors 'self'`` (the Wagtail page preview frames the site from its
  own origin; ``X-Frame-Options: DENY`` still applies elsewhere);
* scripts from the site, ``https://plausible.io`` and ``https://cdn.jsdelivr.net``,
  and four inline scripts by their hash (see "Inline Scripts"). Every other inline
  ``<script>`` block is reported;
* styles from the site and jsDelivr, inline styles allowed;
* images from the site, ``data:`` and any ``https:`` source (webmention avatars);
* media from the site, the CloudFront domain and ``https://s3.amazonaws.com``;
* fonts from the site, ``data:`` and jsDelivr; connections to the site and Plausible.

Inline Scripts
--------------

Lighthouse counts reports as an issue, so the public pages must not cause any. Scripts
belong in static files. Four run inline because they set the color mode before the first
paint: the one of cast-bootstrap5 (``cast_bootstrap5.csp.COLOR_MODE_SCRIPT_HASH``),
the ones of cast-svelte and cast-vue (``COLOR_SCHEME_SCRIPT_HASH`` in ``cast_svelte.csp``
and ``cast_vue.csp``) and
``portfolio/_head.js`` of the portfolio. Settings compute the hashes from the scripts, so
nothing has to be updated by hand. Nonces are no option: visitors who are not logged in
share the same stored HTML (:doc:`guest_pages`).

Some pages for logged-in users still have inline scripts and cause reports: the Wagtail
admin, the Micropub form and its preview, and the e-mail settings of allauth. So does the
page after posting a comment without JavaScript, and the post ``scatter-plot-quartiles``,
whose stored text brings its own script and frame for a notebook.

Reports
-------

``report-uri`` points to ``/csp-report/`` (``homepage.core.csp.csp_report``), on
both the main and the portfolio host. The endpoint accepts POSTs only, is
CSRF-exempt, refuses bodies over 16 KiB with ``413`` and invalid JSON with
``400``, and handles at most five reports per request. It understands the
classic ``application/csp-report`` object with a nested ``csp-report`` object
and the ``application/reports+json`` Reporting API array, including an empty
array. Media type parameters are accepted. An unsupported media type receives
``415`` and a body with the wrong shape receives ``400``, before either can
consume the log budget. Accepted requests receive ``204``.
After parsing the bounded JSON body, it stops scanning the list once it has
accepted five CSP violations. Unsupported entries are skipped without using
the allowance.

Each report becomes one WARNING line on the ``homepage.csp`` logger (the
gunicorn journal in production)::

    CSP report-only violation directive=script-src-elem blocked=https://cdn.example document=site.example/blogs/ source=site.example/static/:12

The line holds the directive, the blocked origin (or a keyword such as
``inline``, ``eval`` or ``data``), and where the violation happened. Fixed
allowlists govern directive names, violation keywords and non-HTTP(S) schemes.
An allowlisted scheme such as ``blob`` is logged by name only. Unknown labels
and schemes become ``other``, and missing fields are shown as ``-``. The
allowlists include names defined in the
`CSP Level 3 specification <https://www.w3.org/TR/CSP3/>`_.

URLs can carry secrets (IndieAuth codes in query strings, allauth confirmation and reset
keys in paths, possibly percent-encoded). For documents and source files on the
report endpoint's origin (same scheme, host and port), a fixed allowlist keeps
the first segment of recognized routes, for example ``site.example/accounts/``,
``site.example/blogs/`` or ``site.example/static/``. Unlisted paths, external
documents and source files, and blocked HTTP(S) resources are logged only as
origins. User info, query strings and fragments are never logged. Every logged field is restricted to a
fixed character set and length. Each worker process logs at most ``CSP_REPORT_LOG_LIMIT_PER_MINUTE``
reports per minute (default 30; production runs four gunicorn workers, so at
most 120 violation lines plus four suppression notices a minute); one notice
marks the rest of that worker's minute as suppressed. The budget is counted in memory under a lock, so the endpoint never
writes to the cache.

Reading the reports on production::

    journalctl -u homepage --since today | grep 'CSP report-only'

Next steps
----------

Collect reports for a while, move the remaining inline scripts to static files, then copy
the directives that produce no legitimate reports into ``SECURE_CSP`` to enforce them.
