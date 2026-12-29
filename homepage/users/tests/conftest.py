import pytest
from cast.models import TemplateBaseDirectory
from wagtail.models import Locale, Page, Site


@pytest.fixture
def site_theme(db):
    """The site with its theme, whose base template the account and user pages extend."""
    Locale.objects.get_or_create(language_code="en")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    TemplateBaseDirectory.objects.create(site=site, name="bootstrap5")
