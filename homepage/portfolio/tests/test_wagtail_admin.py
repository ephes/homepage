import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.test import RequestFactory, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from wagtail.models import GroupPagePermission
from wagtail.rich_text.feature_registry import FeatureRegistry
from wagtail.test.utils.form_data import inline_formset, nested_form_data, rich_text, streamfield

from homepage.portfolio.models import LegalPageSettings, PortfolioIndexPage, ProjectCategory, ProjectPage
from homepage.portfolio.wagtail_hooks import (
    PortfolioHomepageMenuItem,
    PortfolioProjectsMenuItem,
    portfolio_admin_theme,
    register_no_break_feature,
)

from .test_models import add_project, make_portfolio_tree
from .test_seed_command import make_default_site

pytestmark = pytest.mark.django_db


def test_portfolio_admin_theme_links_the_host_aware_stylesheet_route():
    stylesheet = str(portfolio_admin_theme())

    assert stylesheet == '<link rel="stylesheet" href="/portfolio/admin-theme.css">'


@override_settings(DEBUG=False, PORTFOLIO_HOSTS=["design.example.test"], ALLOWED_HOSTS=["*"])
def test_admin_theme_is_served_on_portfolio_hosts_with_a_manifest_safe_url(client):
    response = client.get("/portfolio/admin-theme.css", HTTP_HOST="design.example.test")

    assert response.status_code == 302
    assert response["Location"] == "/static/portfolio/admin.css"
    assert "no-cache" in response["Cache-Control"]


@override_settings(DEBUG=True, PORTFOLIO_HOSTS=["design.example.test"], ALLOWED_HOSTS=["*"])
def test_admin_theme_cache_busts_local_css_changes(client):
    response = client.get("/portfolio/admin-theme.css", HTTP_HOST="design.example.test")

    assert response["Location"].startswith("/static/portfolio/admin.css?v=")


@override_settings(PORTFOLIO_HOSTS=["design.example.test"])
def test_main_host_keeps_wagtails_admin_look(client):
    response = client.get("/portfolio/admin-theme.css")

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/css")
    assert response.content == b""


def test_no_break_feature_has_a_draftail_control_and_stable_html_conversion():
    features = FeatureRegistry()

    register_no_break_feature(features)

    plugin = features.plugins_by_editor["draftail"]["no-break"]
    conversion = features.converter_rules_by_converter["contentstate"]["no-break"]
    assert plugin.data["type"] == "NO_BREAK"
    assert plugin.data["label"] == "NBSP"
    assert plugin.data["description"] == "Kein Umbruch"
    assert "span[data-no-break]" in conversion["from_database_format"]
    assert conversion["to_database_format"]["style_map"]["NO_BREAK"] == {
        "element": "span",
        "props": {"data-no-break": True},
    }


def make_admin_request():
    user = get_user_model().objects.create_superuser(
        username="portfolio-editor",
        email="editor@example.com",
        password="password",
    )
    request = RequestFactory().get("/cms/")
    request.user = user
    return request


def test_portfolio_admin_menu_links_directly_to_the_homepage_editor():
    index = make_portfolio_tree()
    request = make_admin_request()
    item = PortfolioHomepageMenuItem("Startseite", "#", name="portfolio-homepage")

    component = item.render_component(request)

    assert item.is_shown(request) is True
    assert component.label == "Startseite"
    assert component.url == reverse("wagtailadmin_pages:edit", args=[index.pk])


def test_project_admin_menu_lists_drafts_and_exposes_direct_creation():
    index = make_portfolio_tree()
    live_project = add_project(index, "Veröffentlicht")
    draft_project = add_project(index, "Noch nicht öffentlich", publish=False)
    request = make_admin_request()
    item = PortfolioProjectsMenuItem("Projekte", name="portfolio-projects")

    children = item.get_project_menu_items(request)

    assert [(child.label, child.url) for child in children] == [
        (
            "Neues Projekt",
            reverse(
                "wagtailadmin_pages:add",
                args=["portfolio", "projectpage", index.pk],
            ),
        ),
        (
            "Reihenfolge",
            reverse("wagtailadmin_explore", args=[index.pk]) + "?ordering=ord",
        ),
        (
            "Kategorien",
            reverse(ProjectCategory.snippet_viewset.get_url_name("list")),
        ),
        (
            live_project.title,
            reverse("wagtailadmin_pages:edit", args=[live_project.pk]),
        ),
        (
            f"{draft_project.title} (Entwurf)",
            reverse("wagtailadmin_pages:edit", args=[draft_project.pk]),
        ),
    ]


def test_add_only_editor_can_open_the_native_project_form_from_the_sidebar(client):
    owner = make_admin_request().user
    editor = get_user_model().objects.create_user(username="add-only-editor")
    root = make_default_site()
    index = root.add_child(instance=PortfolioIndexPage(title="Test portfolio", slug="test-portfolio", owner=owner))
    foreign_project = add_project(index, "Other editor project", publish=False)
    foreign_project.owner = owner
    foreign_project.save(update_fields=["owner"])

    group = Group.objects.create(name="Add-only portfolio editors")
    editor.groups.add(group)
    group.permissions.add(Permission.objects.get(content_type__app_label="wagtailadmin", codename="access_admin"))
    GroupPagePermission.objects.create(
        group=group,
        page=index,
        permission=Permission.objects.get(content_type__app_label="wagtailcore", codename="add_page"),
    )

    add_url = reverse("wagtailadmin_pages:add", args=["portfolio", "projectpage", index.pk])
    client.force_login(editor)
    response = client.get(add_url)

    assert response.status_code == 200
    request = response.wsgi_request
    assert not index.permissions_for_user(request.user).can_edit()
    assert not PortfolioHomepageMenuItem("Startseite", "#").is_shown(request)
    item = PortfolioProjectsMenuItem("Projekte", name="portfolio-projects")
    assert item.is_shown(request)
    component = item.render_component(request)
    assert [(child.label, child.url) for child in component.menu_items] == [("Neues Projekt", add_url)]


def test_sidebar_page_tree_lists_children_for_editors_only(admin_client, client):
    # The Wagtail sidebar loads its page tree from this API.
    index = make_portfolio_tree()
    project = add_project(index, "Sidebar project")
    url = reverse("wagtailadmin_api:explorer", args=[index.pk])

    response = admin_client.get(url)

    assert response.status_code == 200
    data = response.json()
    assert data["page"]["id"] == index.pk
    assert [child["id"] for child in data["children"]["items"]] == [project.pk]
    anonymous = client.get(url)
    assert anonymous.status_code == 302
    assert anonymous["Location"].startswith(reverse("wagtailadmin_login"))


def test_project_admin_menu_items_are_cached_for_one_request(django_assert_num_queries):
    index = make_portfolio_tree()
    add_project(index, "Projekt")
    request = make_admin_request()
    item = PortfolioProjectsMenuItem("Projekte", name="portfolio-projects")

    assert item.is_shown(request) is True
    children = request._portfolio_project_menu_items

    with django_assert_num_queries(0):
        component = item.render_component(request)

    assert request._portfolio_project_menu_items is children
    assert component.label == "Projekte"


def test_project_admin_menu_permission_queries_do_not_scale_with_project_count():
    index = make_portfolio_tree()
    user = get_user_model().objects.create_user(
        username="portfolio-owner",
        email="owner@example.com",
        password="password",
        is_staff=True,
    )
    index.owner = user
    index.save(update_fields=["owner"])
    group = Group.objects.create(name="Portfolio project creators")
    user.groups.add(group)
    GroupPagePermission.objects.create(
        group=group,
        page=index,
        permission=Permission.objects.get(
            content_type__app_label="wagtailcore",
            codename="add_page",
        ),
    )

    def menu_query_count():
        request = RequestFactory().get("/cms/")
        request.user = get_user_model().objects.get(pk=user.pk)
        item = PortfolioProjectsMenuItem("Projekte", name="portfolio-projects")
        with CaptureQueriesContext(connection) as queries:
            labels = [child.label for child in item.get_project_menu_items(request)]
        return len(queries), labels

    add_project(index, "Nicht eigenes Projekt")
    baseline_queries, baseline_labels = menu_query_count()
    for number in range(12):
        add_project(index, f"Weiteres fremdes Projekt {number}")
    scaled_queries, scaled_labels = menu_query_count()

    assert scaled_queries == baseline_queries
    assert baseline_labels == scaled_labels
    assert "Neues Projekt" in scaled_labels
    assert not any(label.startswith("Weiteres fremdes Projekt") for label in scaled_labels)


def test_project_category_chooser_allows_inline_creation():
    chooser_viewset = ProjectCategory.snippet_viewset.chooser_viewset

    assert chooser_viewset.form_fields == ["name"]


def test_project_editor_exposes_an_optional_end_year_for_periods():
    form = ProjectPage.get_edit_handler().get_form_class()()

    assert form.fields["year"].label == "Jahr / Startjahr"
    assert form.fields["end_year"].label == "Endjahr (optional)"
    assert form.fields["end_year"].required is False
    assert "2021–2024" in form.fields["end_year"].help_text


def test_project_editor_exposes_the_homepage_hero_choice():
    form = ProjectPage.get_edit_handler().get_form_class()()

    assert form.fields["homepage_is_hero"].label == "Hero-Kachel auf der Startseite"
    assert form.fields["homepage_is_hero"].required is False
    assert "Desktop-Raster" in form.fields["homepage_is_hero"].help_text
    assert "Mobil" in form.fields["homepage_is_hero"].help_text


@pytest.mark.django_db
@pytest.mark.parametrize("setting", ["portfoliositesettings", "legalpagesettings", "errorpagesettings"])
def test_unsaved_portfolio_settings_open_in_the_admin(client, setting):
    """A site whose settings were never saved edits the code defaults; Draftail must load them."""
    site = make_portfolio_tree().get_site()
    client.force_login(make_admin_request().user)

    response = client.get(reverse("wagtailsettings:edit", args=("portfolio", setting, site.pk)))

    assert response.status_code == 200


@pytest.mark.django_db
def test_legal_settings_with_stored_html5_line_breaks_open_in_the_admin(client):
    """Legacy line breaks load in the real settings view and round-trip through Draftail."""
    site = make_portfolio_tree().get_site()
    legal = LegalPageSettings.for_site(site)
    legal.imprint_sections = [
        (
            "section",
            {
                "heading": "Synthetic section",
                "copy": [
                    ("address", "<p>A<br>B<BR >C<Br>D<br/>E</p>"),
                    ("paragraph", "<p>A<br>B<BR >C<Br>D<br/><b>E</b></p>"),
                ],
            },
        ),
    ]
    legal.save()
    client.force_login(make_admin_request().user)

    response = client.get(reverse("wagtailsettings:edit", args=("portfolio", "legalpagesettings", site.pk)))

    assert response.status_code == 200
    legal.refresh_from_db()
    for item in legal.imprint_sections[0].value["copy"]:
        assert "<BR >" in item.value.source
        draftail_value = item.block.get_form_state(item.value)
        saved = item.block.value_from_datadict({"copy": draftail_value}, {}, "copy")
        expected_end = "<b>E</b>" if item.block_type == "paragraph" else "E"
        assert saved.source.startswith('<p data-block-key="')
        assert saved.source.partition(">")[2] == f"A<br/>B<br/>C<br/>D<br/>{expected_end}</p>"

    block = legal.imprint_sections[0].value["copy"][0].block
    other_markup = '<p>A<br data-example="value">B<br />C&lt;BR&gt;</p>'
    assert block.value_for_form(block.to_python(other_markup)) == other_markup


@override_settings(ALLOWED_HOSTS=["*"])
def test_draft_with_an_empty_portrait_duo_can_be_saved_and_previewed(client):
    owner = make_admin_request().user
    index = make_portfolio_tree()
    project = add_project(index, "Entwurf", publish=False)
    side = {"image": {"image": "", "decorative": "", "alt_text": ""}, "caption": ""}
    data = nested_form_data(
        {
            "title": project.title,
            "slug": project.slug,
            "teaser_text": rich_text(project.teaser_text),
            "year": project.year,
            "category": project.category_id,
            "service_items": inline_formset([]),
            "content": streamfield([("portrait_duo", {"left": side, "right": side})]),
            "comments": inline_formset([]),
        }
    )
    client.force_login(owner)

    preview_url = reverse("wagtailadmin_pages:preview_on_edit", args=[project.pk])
    preview = client.post(preview_url, data)
    assert preview.status_code == 200
    assert preview.json()["is_valid"] is True
    preview = client.get(preview_url)
    assert preview.status_code == 200
    assert b"project-image-pair--portrait" in preview.content

    response = client.post(reverse("wagtailadmin_pages:edit", args=[project.pk]), data)
    assert response.status_code == 302
    [block] = ProjectPage.objects.get(pk=project.pk).get_latest_revision_as_object().content
    assert block.block_type == "portrait_duo"
    assert block.value["left"]["image"] is None
