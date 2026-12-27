"""The blog of ``PATH_LANGUAGES`` is German, every other page stays English (docs/deploy.rst, "Page Language")."""

import json
from datetime import timedelta
from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup
from cast.devdata import create_user
from cast.models import Audio, Blog, Post, TemplateBaseDirectory
from django.conf import settings
from django.http import HttpResponse
from django.test import RequestFactory
from django.utils import translation
from wagtail.models import Collection, Locale, Page, Site

from homepage.core.language import path_language

GERMAN = "/blogs/das_claas_und_nora_blog/"
ENGLISH = "/blogs/ephes_blog/"


@pytest.fixture(autouse=True)
def _no_active_language():
    translation.deactivate()
    yield
    translation.deactivate()


@pytest.fixture
def pages(db):
    """Two blogs, each with a post that has an audio."""
    Locale.objects.get_or_create(language_code="en")
    if not Collection.objects.exists():
        Collection.add_root(name="Root")
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    TemplateBaseDirectory.objects.create(site=site, name="bootstrap5")
    owner = create_user(name="language-owner")
    audio = Audio.objects.create(
        user=owner, title="Synthetic", m4a="cast_audio/synthetic.m4a", duration=timedelta(minutes=1)
    )
    for path in (GERMAN, ENGLISH):
        blog = root.add_child(instance=Blog(title="Synthetic Blog", slug=path.split("/")[-2], owner=owner))
        body = [{"type": "overview", "value": [{"type": "audio", "value": audio.pk}]}]
        blog.add_child(instance=Post(title="Synthetic", slug="post", owner=owner, body=json.dumps(body)))


def language_and_player(client, path):
    response = client.get(path)
    assert response.status_code == 200
    soup = BeautifulSoup(response.content, "html.parser")
    player = soup.find("podlove-player")
    return soup.html["lang"], json.loads(player.get("data-texts", "{}")) if player else None


def test_navigation_of_the_site_is_german(client, pages):
    german, english = (client.get(f"{path}post/").content.decode() for path in (GERMAN, ENGLISH))
    for text in (">Start</a>", "Zurück zum Blog", "Mastodon-Profil von"):
        assert text in german
        assert text not in english
    assert ">Home<" in english
    assert "Mastodon profile for" in english
    assert 'data-label-instance="Enter your Mastodon instance (e.g. mastodon.social)"' in english
    assert "Enter your Mastodon instance" not in german


def test_one_process_serves_both_languages(client, pages):
    for _ in range(2):
        language, texts = language_and_player(client, f"{GERMAN}post/")
        assert language == "de"
        assert texts["load"] == "Player laden"
        assert language_and_player(client, GERMAN)[0] == "de"

        assert language_and_player(client, f"{ENGLISH}post/") == ("en-us", {})
        assert language_and_player(client, ENGLISH)[0] == "en-us"


def test_feeds_name_the_language_and_keep_ids_and_dates(client, pages, settings):
    atom = "{http://www.w3.org/2005/Atom}"

    def feeds(path):
        rss = ElementTree.fromstring(client.get(f"{path}feed/rss.xml").content).find("channel")
        entries = ElementTree.fromstring(client.get(f"{path}feed/atom.xml").content)
        return rss.findtext("language"), [
            [[item.findtext(name) for name in ("guid", "link", "pubDate")] for item in rss.iter("item")],
            [
                [e.findtext(atom + name) for name in ("id", "published", "updated")]
                for e in entries.iter(f"{atom}entry")
            ],
        ]

    language, items = feeds(GERMAN)
    assert language == "de"
    assert [len(entries) for entries in items] == [1, 1]
    assert feeds(ENGLISH)[0] == "en-us"
    settings.PATH_LANGUAGES = {}
    assert feeds(GERMAN) == ("en-us", items)


def test_missing_page_of_the_blog_is_german(client, pages):
    response = client.get(f"{GERMAN}missing/")
    assert response.status_code == 404
    assert b'<html lang="de"' in response.content
    assert b'<html lang="en-us"' in client.get(f"{ENGLISH}missing/").content


@pytest.mark.parametrize(
    "path, expected",
    [(GERMAN, "de"), (f"{GERMAN}post/", "de"), (ENGLISH, "en-us"), ("/blogs/das_claas_und_nora_blog_2/", "en-us")],
)
def test_language_ends_with_the_request(path, expected):
    seen = []

    def view(request):
        seen.append(translation.get_language())
        raise RuntimeError("synthetic")

    with pytest.raises(RuntimeError):
        path_language(view)(RequestFactory().get(path))
    assert seen == [expected]
    assert translation.get_language() == settings.LANGUAGE_CODE
    path_language(lambda request: HttpResponse())(RequestFactory().get(path))
    assert translation.get_language() == settings.LANGUAGE_CODE
