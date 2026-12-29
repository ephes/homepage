Search and Social Metadata
==========================

Blog posts
----------

Homepage uses django-cast's Bootstrap 5 post template contract. Post metadata is
owned by the Wagtail page and rendered as follows:

* ``seo_title`` supplies the HTML title, Open Graph title, Twitter title, and
  ``BlogPosting`` headline; the page title is the fallback.
* ``search_description`` supplies the standard, Open Graph, Twitter, and
  ``BlogPosting`` descriptions; the page title is the fallback.
* ``cover_image`` supplies a focal-point-aware 1200x630 JPEG. The parent blog
  cover is the fallback when a post has no cover.
* Post pages emit a canonical URL, ``og:site_name``, article publication and
  modification times, and ``BlogPosting`` JSON-LD.
* The ephes blog adds ``twitter:creator=@ephes`` locally. Generic django-cast
  themes do not hard-code a site account.

The deployed django-cast 0.2.64 lock accepts ``seo_title`` and
``search_description`` on post and episode create/update and returns them on
reads. Homepage's matching cast-bootstrap5 templates expose that contract in
production, and Daybook's validated metadata sidecar delivers the owned
weeknote fields with the draft overview.

Blog lists
----------

The blog list (``/blogs/<blog>/``) has exactly one ``<link rel="canonical">``.
django-cast sets it to the blog URL on every page of the list, so follow-up
pages would point to the first page. Homepage's
``homepage/templates/cast/bootstrap5/blog_list_of_posts.html`` replaces that
value with the ``list_canonical_url`` tag
(``homepage/core/templatetags/seo_tags.py``), the same rule as on
python-podcast:

* page 1 points to the list without parameters;
* follow-up pages (``?page=2``, also ``?page=last``) point to themselves with
  only the ``page`` parameter. Only ``page`` and tracking parameters
  (``utm_*``, ``gclid``, ``fbclid``, ``msclkid``, ``mc_cid``, ``mc_eid``) are
  allowed for that;
* a list with any other parameter, even an empty one, points to the
  unfiltered list. That covers the facets (closed to crawlers in
  ``robots.txt``), the date range, searches and orderings.

Pages for guests from memory (:doc:`guest_pages`) are rendered without tracking and
empty parameters. ``?page=2&search=`` is then exactly the page ``?page=2``, and names
itself like it.

The rule applies to the Bootstrap 5 theme, the theme both blogs use and
crawlers see. The other selectable themes keep django-cast's canonical.

The same template adds a website card for link previews: ``og:url`` is the
list's canonical URL, ``og:title`` and ``og:description`` (and their
``twitter:`` twins) repeat the HTML title and the description tag
(``search_description``, the title as fallback), ``og:type`` is ``website``
and ``og:site_name`` the blog's name. A blog with a cover image names it as
``og:image``/``twitter:image`` in django-cast's social rendition
(``SOCIAL_COVER_RENDITION_SPEC``, the same image posts without their own
cover fall back to) with ``twitter:card`` set to ``summary_large_image``.
The rendition is a 1200x630 JPEG when the cover is at least that large;
Wagtail does not upscale, so a smaller cover gives a smaller image of the
same aspect ratio, and the ``og:image:width``/``height`` tags name its real
size. Without a cover, or when the rendition cannot be made (missing file,
storage error, logged), the card has no image and ``twitter:card`` is
``summary``. ``update_blog_cover_image`` (``docs/development.rst``) creates
the rendition when it installs a cover; otherwise the first request creates
it. A rendition whose stored file was deleted is reused as is, as on posts:
Wagtail does not check the storage for existing renditions.

Pages outside Wagtail
---------------------

``/``, ``/jochen/`` and ``/katharina/`` are Django views without a Wagtail
page or blog, so cast-bootstrap5's ``meta`` block would write an empty
description and author. Their templates replace that block with
``homepage/templates/pages/_page_meta.html``, which writes one
``description`` and ``author`` and a website card (``og:title`` equal to the
HTML title, ``og:description``, ``og:url`` as the absolute path without
query, ``og:type=website``, ``og:site_name`` "Wersdörfer Family"). The texts
reuse what the site already shows: the home page's tagline, the names and
taglines of the profile cards. Change them in the page templates, together
with the page's ``title`` block. These pages have no canonical link and are
not in the sitemap.

Feed autodiscovery
------------------

Feed readers find a blog's feeds through ``<link rel="alternate">`` in the
``<head>``. The ``blog_feed_links`` tag
(``homepage/core/templatetags/seo_tags.py``) writes one link to the RSS feed
(``/blogs/<blog>/feed/rss.xml``) and one to the Atom feed
(``/blogs/<blog>/feed/atom.xml``), each titled with the blog's name:

* every page of the Bootstrap 5 theme with a ``blog`` in its context, that is
  the blog list and the posts (``homepage/templates/cast/bootstrap5/base.html``);
* the home page ``/`` and the IndieAuth profile ``/jochen/``, which name the
  feeds of ``ephes_blog``.

The tag uses the same check as django-cast's feed routes: a live blog of the
requested Wagtail site without view restrictions. A blog behind a password,
login or group restriction therefore names no feed (its feed answers 404), and
the portfolio host never names the blog feeds. ``noindex`` does not hide the
links: the family blog's feeds stay discoverable for feed readers, as its
pages are.

Sitemap
-------

``/sitemap.xml`` (``homepage.core.sitemaps``, built on
``wagtail.contrib.sitemaps``) lists the live, public Wagtail pages of the
requested site. The main host lists the blogs and their posts, the portfolio
host (``PORTFOLIO_HOSTS``, ``design.wersdoerfer.de``) the portfolio page and
its projects. Left out are

* blogs with ``noindex`` and everything below them (the family blog);
* drafts and pages behind a password, login or group restriction;
* pages of the plain Wagtail ``Page`` type, which have no template of their
  own. The main site's root ``/blogs/`` is such a placeholder and redirects to the
  front page (``homepage.core.views.blogs_root``);
* django-cast home pages set up as an alias (``alias_for_page``), which only
  redirect to their target;
* pages whose URL a Django route serves instead of Wagtail. The check resolves
  the path with the URL configuration of the requested host, because Wagtail
  sits below ``/blogs/`` on the main host and at ``/`` on the portfolio host.

Entries use the hostname and port of the Wagtail ``Site``, like the canonical
links. Both sites must name their public host with port 443 in Wagtail
(Settings → Sites): ``wersdoerfer.de`` and ``design.wersdoerfer.de``.
Otherwise the sitemap lists wrong URLs.

``robots.txt`` names the sitemap of the same site after its rules:
``Sitemap: https://wersdoerfer.de/sitemap.xml`` on the main host,
``Sitemap: https://design.wersdoerfer.de/sitemap.xml`` on the portfolio host.
Hosts without a site of their own fall back to the default site. Without
any Wagtail site (no default either) the sitemap answers 404 and
``robots.txt`` names none.

Authoring guidance
------------------

Use the visible post title as ``seo_title`` unless a long themed title needs a
faithful shorter form. Write ``search_description`` as one or two plain-text
sentences describing the main theme; roughly 140–170 characters is a useful
target. Do not paste the whole opening section into the description.

Covers are optional. Prefer a representative image already used by the post;
otherwise use an intentional rendered-preview capture or the blog-level
fallback. Always provide useful alt text for a post-specific cover.

Verification
------------

After deployment, inspect the rendered ``<head>`` on staging and verify that:

* title and description tags are non-empty, on ``/``, ``/jochen/``,
  ``/katharina/`` and the blog lists too, which also carry ``og:title``;
* there is exactly one canonical URL;
* image tags use absolute URLs and report 1200x630 dimensions (smaller for a
  cover below that size);
* no empty ``og:image`` or ``twitter:image`` tag is emitted;
* ``article:published_time`` and ``article:modified_time`` are ISO 8601 values;
* the ``application/ld+json`` block parses as JSON and identifies a
  ``BlogPosting``; and
* unlisted family posts retain their inherited ``noindex`` directive;
* ``/blogs/<blog>/?page=2`` names itself as canonical; and
* ``/sitemap.xml`` on both hosts lists public pages of that host only, and
  ``robots.txt`` names it;
* a blog list, a post, ``/`` and ``/jochen/`` name the RSS and Atom feeds
  with ``rel="alternate"``, and the portfolio host names none.
