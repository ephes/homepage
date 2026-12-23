"""Uploaded Micropub photos are Wagtail images: the CMS opens the post and keeps the photo when saving."""

from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import pytest
from bs4 import BeautifulSoup
from cast.models import Post
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.urls import reverse
from django_vite.core.asset_loader import DjangoViteAssetLoader
from PIL import ExifTags, Image
from wagtail.images import get_image_model
from wagtail.signals import page_published
from wagtail.test.utils.form_data import inline_formset, nested_form_data, rich_text, streamfield
from wagtail.utils.file import hash_filelike

from .handler import MicropubContentError, MicropubInternalError
from .photos import uploaded_photo_name
from .test_media_upload import GIF, LATITUDE, encode, gps_in_xmp, gps_of, upload
from .test_micropub_permissions import HOST, blogs, create, users  # noqa: F401
from .test_micropub_publication import micropub_json

pytestmark = pytest.mark.django_db

WagtailImage = get_image_model()
FOREIGN = "https://example.test/photo.jpg"


def body_blocks(post):
    """The blocks of the post's text as stored, without their ids."""
    post = Post.objects.get(pk=post.pk)
    (section,) = post.body.raw_data
    return [(block["type"], block["value"]) for block in section["value"]]


def store(data=None):
    """Put a photo where the media endpoint stores uploads and return its public address."""
    name = f"indieweb/media/{uuid4().hex}.jpg"
    stored = default_storage.save(name, ContentFile(data or encode("JPEG", gps=False)))
    return f"http://{HOST}{default_storage.url(stored)}"


def save_in_cms(client, user, post):
    """Open the post in the editor and save it as the editor would, with its blocks unchanged."""
    client.force_login(user)
    url = reverse("wagtailadmin_pages:edit", args=[post.pk])
    response = client.get(url)
    assert response.status_code == 200
    features = Post.body.field.stream_block.child_blocks["overview"].child_blocks["paragraph"].features
    blocks = [
        (
            kind,
            (
                rich_text(value, features=features)
                if kind == "paragraph"
                else value if isinstance(value, dict) else str(value)
            ),
        )
        for kind, value in body_blocks(post)
    ]
    form = response.context["form"]
    data = {name: form[name].value() or "" for name in ("title", "slug", "visible_date")}
    data |= nested_form_data({"body": streamfield([("overview", streamfield(blocks))])})
    for name, formset in form.formsets.items():
        data |= nested_form_data({name: inline_formset([])})
    data |= {"comments-" + key: value for key, value in inline_formset([]).items()}
    response = client.post(url, {**data, "action-publish": "action-publish"})
    assert response.status_code == 302, response.context["form"].errors


def public_page(client, url):
    # Without requiring a frontend asset build.
    with patch.object(DjangoViteAssetLoader, "generate_vite_asset", return_value=""):
        response = client.get(url)
    assert response.status_code == 200
    return response.content.decode()


def shows(page, image):
    """The original stands in until the worker has created the renditions, where browsers can show it."""
    originals = [] if image.file.name.endswith((".heic", ".heif")) else [image.file.url]
    return any(url in page for url in [*originals, *(rendition.url for rendition in image.renditions.all())])


@pytest.mark.parametrize("route", ["micropub", "media"])
def test_uploaded_photo_survives_saving_in_the_cms(client, blogs, users, route):  # noqa: F811
    response = upload(client, users["publisher"], route, encode("JPEG"), "photo.jpg", "image/jpeg")
    assert response.status_code == 201
    if route == "media":
        properties = {"content": ["Look"], "mp-channel": ["alpha"], "photo": [response["Location"]]}
        assert micropub_json(client, users["publisher"], properties).status_code == 201
    post, image = Post.objects.get(), WagtailImage.objects.get()
    assert body_blocks(post) == [("image", image.pk), ("paragraph", "<p>Look</p>")]

    save_in_cms(client, users["admin"], post)

    photo, text = body_blocks(post)
    assert photo == ("image", image.pk)
    assert BeautifulSoup(text[1], "html.parser").get_text() == "Look"
    page = public_page(client, post.get_url())
    assert shows(page, image)


def test_image_carries_the_alt_text_and_the_title_of_the_post(blogs, users):  # noqa: F811
    first, second = store(), store()
    photos = {"photo": [first, second], "mp-photo-alt": ['A "cat" & <dog>']}
    create(users["publisher"], **{"name": ["Trip"], "mp-channel": ["alpha"], **photos})

    images = WagtailImage.objects.order_by("pk")
    assert [(image.title, image.description) for image in images] == [("Trip", 'A "cat" & <dog>'), ("Trip", "")]
    assert [kind for kind, _ in body_blocks(Post.objects.get())] == ["image", "image", "paragraph"]
    for image in images:
        assert image.uploaded_by_user == users["publisher"]
        assert (image.width, image.height, image.file_size) == (640, 320, image.file.size)
        with image.open_file() as file:
            assert image.file_hash == hash_filelike(file)
        assert image.file.name.startswith("original_images/")


def test_draft_with_a_photo_opens_in_the_cms(client, blogs, users):  # noqa: F811
    create(users["admin"], **{"mp-channel": ["alpha"], "photo": [store()], "post-status": ["draft"]})
    post = Post.objects.get()
    assert not post.live

    save_in_cms(client, users["admin"], post)

    post = Post.objects.get()
    assert post.live
    assert body_blocks(post)[0] == ("image", WagtailImage.objects.get().pk)


@pytest.mark.parametrize(
    ("image_format", "name", "content_type"),
    [("PNG", "photo.png", "image/png"), ("WEBP", "photo.webp", "image/webp"), ("HEIF", "photo.heic", "image/heic")],
)
def test_other_formats_are_published_as_images(client, blogs, users, image_format, name, content_type):  # noqa: F811
    response = upload(client, users["admin"], "micropub", encode(image_format), name, content_type)

    assert response.status_code == 201
    image = WagtailImage.objects.get()
    assert body_blocks(Post.objects.get())[0] == ("image", image.pk)
    page = public_page(client, response["Location"])
    assert shows(page, image)


def test_gif_stays_an_animation_at_its_address(client, blogs, users):  # noqa: F811
    assert upload(client, users["admin"], "micropub", GIF, "loop.gif", "image/gif").status_code == 201

    (kind, value), _ = body_blocks(Post.objects.get())
    assert kind == "paragraph"
    assert value.startswith('<p><img src="http://testserver/media/indieweb/media/')
    assert not WagtailImage.objects.exists()


def test_photo_stored_with_gps_before_becomes_an_image_without_it(blogs, users):  # noqa: F811
    data = encode("JPEG")
    url = store(data)
    create(users["admin"], **{"mp-channel": ["alpha"], "photo": [url]})

    with WagtailImage.objects.get().open_file() as file, Image.open(file) as image:
        assert gps_of(image) == {}
        assert image.getexif()[ExifTags.Base.Make] == "Example"
    with default_storage.open(url.partition("/media/")[2]) as file:
        original = file.read()
    assert original == data
    with Image.open(BytesIO(original)) as image:
        assert gps_of(image)[ExifTags.GPS.GPSLatitude] == LATITUDE


def test_uploaded_photo_inside_html_splits_its_paragraph(blogs, users):  # noqa: F811
    url = store()
    html = f'<p>a &lt; <em>b</em><img src="{url}" alt="Cat"><br>c</p><p><img src="{url}"><br></p>'
    create(users["admin"], **{"mp-channel": ["alpha"], "content": [{"html": html}]})

    first, second = WagtailImage.objects.order_by("pk")
    assert first.description == "Cat"
    assert body_blocks(Post.objects.get()) == [
        ("paragraph", "<p>a &lt; <em>b</em></p>"),
        ("image", first.pk),
        ("paragraph", "<p><br/>c</p>"),
        ("image", second.pk),
    ]


@pytest.mark.parametrize(
    "url",
    [
        FOREIGN,
        # An upload that is no picture, and a name that is no upload.
        "http://testserver/media/indieweb/media/0123456789abcdef0123456789abcdef.mp4",
        "http://testserver/media/indieweb/media/photo.jpg",
        "https://example.test/other/indieweb/media/0123456789abcdef0123456789abcdef.jpg",
    ],
)
def test_photo_that_was_not_uploaded_here_stays_at_its_address(client, blogs, users, url):  # noqa: F811
    own = store()
    create(users["admin"], **{"mp-channel": ["alpha"], "photo": [url], "content": ["Look"]})
    assert body_blocks(Post.objects.get()) == [
        ("paragraph", f'<p><img src="{url}" alt=""></p>'),
        ("paragraph", "<p>Look</p>"),
    ]
    assert not WagtailImage.objects.exists()

    # Next to an uploaded photo too, and the CMS keeps both.
    html = f'<p><img src="{own}"><img src="{url}"></p>'
    create(users["admin"], **{"name": ["Both"], "mp-channel": ["alpha"], "content": [{"html": html}]})
    post = Post.objects.get(slug="both")
    assert body_blocks(post)[1] == ("paragraph", f'<p><img src="{url}"></p>')
    save_in_cms(client, users["admin"], post)
    (kind, _), (_, text) = body_blocks(post)
    assert kind == "image"
    assert f'><img src="{url}"></p>' in text


def test_absolute_storage_address_must_match_exactly(monkeypatch):
    name = "indieweb/media/0123456789abcdef0123456789abcdef.jpg"
    monkeypatch.setattr(default_storage, "url", lambda name: f"https://media.example.test/{name}")

    assert uploaded_photo_name(f"https://media.example.test/{name}") == name
    assert uploaded_photo_name(f"https://elsewhere.example.test/{name}") is None


def original_images():
    return default_storage.listdir("original_images")[1] if default_storage.exists("original_images") else []


def test_rejected_post_leaves_no_image(blogs, users):  # noqa: F811
    url = store()
    missing = f"http://{HOST}/media/indieweb/media/{uuid4().hex}.jpg"
    damaged = store(encode("JPEG", gps=False)[:-300])
    before = original_images()
    position = store(gps_in_xmp())
    for photos in ([url, missing], [url, damaged], [url, position], [url, {"value": url, "alt": "x" * 256}]):
        with pytest.raises(MicropubContentError):
            create(users["admin"], **{"mp-channel": ["alpha"], "photo": photos})

    with patch("wagtail.models.Revision.publish", side_effect=RuntimeError), pytest.raises(MicropubInternalError):
        create(users["admin"], **{"mp-channel": ["alpha"], "photo": [url]})

    assert not Post.objects.exists()
    assert not WagtailImage.objects.exists()
    assert original_images() == before
    assert default_storage.exists(url.partition("/media/")[2])


@pytest.mark.django_db(transaction=True)
def test_error_after_the_commit_keeps_the_files_of_the_published_post(blogs, users):  # noqa: F811
    def fail_after_commit(**kwargs):
        transaction.on_commit(fail)

    def fail():
        raise RuntimeError

    page_published.connect(fail_after_commit)
    try:
        with pytest.raises(MicropubInternalError):
            create(users["admin"], **{"mp-channel": ["alpha"], "photo": [store()]})
    finally:
        page_published.disconnect(fail_after_commit)

    assert Post.objects.get().live
    image = WagtailImage.objects.get()
    assert image.file.storage.exists(image.file.name)
