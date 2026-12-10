"""Micropub photos with alternative text, and the media endpoint ``q=config`` names.

A photo is a URL string (form clients name its alternative text in
``mp-photo-alt`` at the same position) or a JSON object ``{"value", "alt"}``.
Without alternative text the image gets an empty ``alt``; other shapes are
refused with ``400`` instead of being dropped.
"""

import json

import pytest
from bs4 import BeautifulSoup
from cast.models import Post
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from indieweb.models import Token

from .converters import ContentConverter
from .handler import CastPostMicropubHandler, MicropubContentError
from .test_micropub_permissions import HOST, blogs, create, micropub_post, users  # noqa: F401
from .test_micropub_publication import body_html, micropub_json

PHOTO = "https://example.test/photo.jpg"
OTHER = "https://example.test/other.jpg"


def images(blocks):
    html = "".join(value for block_type, value in blocks if block_type == "paragraph")
    return [(img["src"], img["alt"]) for img in BeautifulSoup(html, "html.parser").find_all("img")]


@pytest.mark.parametrize(
    ("properties", "expected"),
    [
        ({"photo": [PHOTO]}, [(PHOTO, "")]),
        ({"photo": [PHOTO, OTHER], "mp-photo-alt": ["A cat", "A dog"]}, [(PHOTO, "A cat"), (OTHER, "A dog")]),
        ({"photo": [PHOTO, OTHER], "mp-photo-alt": ["A cat"]}, [(PHOTO, "A cat"), (OTHER, "")]),
        ({"photo": [{"value": PHOTO, "alt": 'A "cat" & <dog>'}]}, [(PHOTO, 'A "cat" & <dog>')]),
        ({"photo": [{"value": PHOTO}]}, [(PHOTO, "")]),
        ({"photo": [{"value": PHOTO, "alt": "Object"}], "mp-photo-alt": ["Form"]}, [(PHOTO, "Object")]),
        # A blank form field is no photo; the alt texts keep their positions.
        ({"photo": ["", OTHER], "mp-photo-alt": ["unused", "A dog"]}, [(OTHER, "A dog")]),
        ({"photo": []}, []),
    ],
)
def test_photo_values_become_images_with_their_alt_text(properties, expected):
    assert images(ContentConverter().convert_content("", properties)) == expected


@pytest.mark.parametrize(
    "properties",
    [
        {"photo": [{"url": PHOTO, "alt": "x"}]},
        {"photo": [{"value": PHOTO, "alt": "x", "width": 100}]},
        {"photo": [{"value": 1}]},
        {"photo": [{"value": PHOTO, "alt": ["x"]}]},
        {"photo": [{"value": PHOTO, "alt": None}]},
        {"photo": [[PHOTO]]},
        {"photo": [42]},
        {"photo": [None]},
        {"photo": [PHOTO], "mp-photo-alt": [{"text": "x"}]},
        {"photo": [PHOTO], "mp-photo-alt": [None]},
        {"photo": [PHOTO], "mp-photo-alt": "A cat"},
        {"photo": [PHOTO], "mp-photo-alt": 3},
    ],
)
def test_other_photo_shapes_are_refused(properties):
    with pytest.raises(ValueError):
        ContentConverter().convert_content("", properties)


@pytest.mark.django_db
def test_handler_refuses_an_unknown_photo_shape_without_creating_a_post(blogs, users):  # noqa: F811
    with pytest.raises(MicropubContentError):
        create(users["admin"], **{"mp-channel": ["alpha"], "photo": [{"url": PHOTO}]})
    assert not Post.objects.exists()


@pytest.mark.django_db
def test_handler_stores_a_photo_object_with_its_alt_text(blogs, users):  # noqa: F811
    create(users["admin"], **{"mp-channel": ["alpha"], "photo": [{"value": PHOTO, "alt": "A cat on a mat"}]})

    img = BeautifulSoup(body_html(Post.objects.get()), "html.parser").img
    assert (img["src"], img["alt"]) == (PHOTO, "A cat on a mat")


@pytest.mark.django_db
def test_form_create_stores_mp_photo_alt(client, blogs, users):  # noqa: F811
    response = micropub_post(
        client,
        users["publisher"],
        {"h": "entry", "content": "Look", "mp-channel": "alpha", "photo[]": [PHOTO], "mp-photo-alt[]": ["A cat"]},
    )

    assert response.status_code == 201
    img = BeautifulSoup(body_html(Post.objects.get()), "html.parser").img
    assert (img["src"], img["alt"]) == (PHOTO, "A cat")


@pytest.mark.django_db
def test_json_create_stores_mp_photo_alt(client, blogs, users):  # noqa: F811
    response = micropub_json(
        client,
        users["publisher"],
        {"content": ["Look"], "mp-channel": ["alpha"], "photo": [PHOTO], "mp-photo-alt": ["A cat"]},
    )

    assert response.status_code == 201
    img = BeautifulSoup(body_html(Post.objects.get()), "html.parser").img
    assert (img["src"], img["alt"]) == (PHOTO, "A cat")


@pytest.mark.django_db
@pytest.mark.parametrize("alt", ["A cat", 3, [None], [["A cat"]]])
def test_json_create_refuses_malformed_mp_photo_alt(client, blogs, users, alt):  # noqa: F811
    response = micropub_json(
        client,
        users["publisher"],
        {"content": ["Look"], "mp-channel": ["alpha"], "photo": [PHOTO], "mp-photo-alt": alt},
    )

    assert response.status_code == 400
    assert not Post.objects.exists()


@pytest.mark.django_db
def test_flat_json_create_reads_a_scalar_mp_photo_alt_as_one_value(client, blogs, users):  # noqa: F811
    """Flat JSON (no ``properties`` envelope) wraps every scalar in a list, as for ``photo`` itself.

    The whole string is the first photo's alternative text, the same as a
    form-encoded ``mp-photo-alt=...``; it is never indexed character by character.
    """
    token = Token.objects.create(
        owner=users["publisher"], me=f"http://{HOST}/", client_id="https://client.example/", scope="create"
    )
    response = client.post(
        reverse("indieweb:micropub"),
        json.dumps({"h": "entry", "content": "Look", "mp-channel": "alpha", "photo": PHOTO, "mp-photo-alt": "A cat"}),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {token.key}",
    )

    assert response.status_code == 201
    img = BeautifulSoup(body_html(Post.objects.get()), "html.parser").img
    assert (img["src"], img["alt"]) == (PHOTO, "A cat")


@pytest.mark.django_db
def test_json_photo_object_is_refused_by_the_endpoint_not_dropped(client, blogs, users):  # noqa: F811
    """django-indieweb (locked commit) accepts only URL strings for ``photo``.

    The handler already stores photo objects with their alt text; until the
    endpoint lets them through, the request fails loudly and creates nothing.
    """
    response = micropub_json(
        client,
        users["publisher"],
        {"content": ["Look"], "mp-channel": ["alpha"], "photo": [{"value": PHOTO, "alt": "A cat"}]},
    )

    assert response.status_code == 400
    assert not Post.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize("query", ["config", "media-endpoint"])
def test_config_names_the_django_indieweb_media_endpoint(client, blogs, users, query):  # noqa: F811
    token = Token.objects.create(
        owner=users["publisher"], me=f"http://{HOST}/", client_id="https://client.example/", scope="create media"
    )

    response = client.get(reverse("indieweb:micropub"), {"q": query}, HTTP_AUTHORIZATION=f"Bearer {token.key}")

    assert response.status_code == 200
    config = json.loads(response.content)
    assert config["media-endpoint"] == f"http://{HOST}{reverse('indieweb:media')}"
    if query == "config":
        assert config["syndicate-to"] == []
        assert config["channels"] == [{"uid": "alpha", "name": "Alpha"}]
        assert "media-endpoint" in config["q"]
    assert "media-endpoint" not in CastPostMicropubHandler().get_config(users["publisher"])


# test_micropub management command


@pytest.mark.django_db
def test_test_micropub_refuses_to_publish_without_debug_or_publish(settings, blogs, users):  # noqa: F811
    settings.DEBUG = False

    with pytest.raises(CommandError, match="--publish"):
        call_command("test_micropub", username="admin", blog="alpha")
    assert not Post.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize(("debug", "options"), [(False, {"publish": True}), (True, {})])
def test_test_micropub_publishes_with_publish_or_under_debug(settings, blogs, users, debug, options):  # noqa: F811
    settings.DEBUG = debug

    call_command("test_micropub", username="admin", blog="alpha", **options)

    assert Post.objects.get().live


@pytest.mark.django_db
@pytest.mark.parametrize(("options", "message"), [({"username": "missing"}, "not found"), ({"blog": "nope"}, "")])
def test_test_micropub_failures_exit_non_zero(settings, blogs, users, options, message):  # noqa: F811
    settings.DEBUG = True

    with pytest.raises(CommandError, match=message):
        call_command("test_micropub", **{"username": "admin", **options})
    assert not Post.objects.exists()
