"""XML sitemap of the indexable Wagtail pages (``/sitemap.xml``, docs/seo.rst).

Wagtail's sitemap lists every live, public page of the request's site: the
main site on wersdoerfer.de, the portfolio site on its own host
(``PORTFOLIO_HOSTS``). This sitemap leaves out pages that search engines
should not index:

* pages below a blog with ``noindex`` set (the blog itself and all its posts
  render ``<meta name="robots" content="noindex">``);
* pages of the plain Wagtail ``Page`` type. They have no template of their own;
  the main site's root ``/blogs/`` is such a placeholder;
* django-cast home pages set up as an alias (``alias_for_page``): they only
  redirect to the page they stand for;
* pages whose URL a Django route serves instead of Wagtail. The check resolves
  the path with the URL configuration of the request's host.

Drafts and pages behind a password, login or group restriction are not listed
either (Wagtail's ``live().public()``). Locations use the Wagtail ``Site``
hostname and port, like the canonical links of the pages.
"""

from urllib.parse import unquote, urlsplit

from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.urls import Resolver404, resolve
from wagtail import views as wagtail_views
from wagtail.contrib.sitemaps import Sitemap


class IndexablePagesSitemap(Sitemap):
    def items(self):
        from cast.models import Blog, HomePage
        from wagtail.models import Page

        pages = (
            super()
            .items()
            .exclude(content_type=ContentType.objects.get_for_model(Page))
            .exclude(pk__in=HomePage.objects.filter(alias_for_page__isnull=False).values("pk"))
        )
        noindex_paths = list(Blog.objects.filter(noindex=True).values_list("path", flat=True))
        if noindex_paths:
            below_noindex_blog = Q()
            for path in noindex_paths:
                below_noindex_blog |= Q(path__startswith=path)
            pages = pages.exclude(below_noindex_blog)
        return pages

    def _urls(self, page, protocol, domain):
        urlconf = getattr(self.request, "urlconf", None)
        return [url for url in super()._urls(page, protocol, domain) if _served_by_wagtail(url["location"], urlconf)]


def _served_by_wagtail(location: str, urlconf: str | None) -> bool:
    try:
        # Locations are percent-encoded (Unicode slugs); Django resolves the
        # decoded request path.
        match = resolve(unquote(urlsplit(location).path), urlconf=urlconf)
    except Resolver404:
        return False
    return match.func is wagtail_views.serve
