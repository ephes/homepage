"""Uploaded Micropub photos are stored without the place where they were taken."""

import struct
from io import BytesIO
from zlib import crc32

import pytest
from cast.models import Post
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from indieweb.models import Token
from PIL import ExifTags, Image, ImageChops, ImageCms, ImageOps, ImageStat

from .test_micropub_permissions import HOST, blogs, users  # noqa: F401

pytestmark = pytest.mark.django_db

LATITUDE = (12.0, 34.0, 56.0)
ICC_PROFILE = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
XMP_GPS = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><exif:GPSLatitude>12,34.5N</exif:GPSLatitude></x:xmpmeta>'
GIF = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff;"
ORIENTATION = ExifTags.Base.Orientation
MAKE = ExifTags.Base.Make


def picture():
    """A picture whose corners differ, so a lost rotation or colour shows."""
    image = Image.new("RGB", (640, 320), "red")
    image.paste("blue", (320, 0, 640, 160))
    image.paste("green", (0, 160, 320, 320))
    return image


def encode(image_format, *, gps=True, **options):
    exif = Image.Exif()
    exif[ORIENTATION] = 6
    exif[MAKE] = "Example"
    if gps:
        exif.get_ifd(ExifTags.IFD.GPSInfo)[ExifTags.GPS.GPSLatitude] = LATITUDE
    output = BytesIO()
    picture().save(output, image_format, exif=exif, icc_profile=ICC_PROFILE, **options)
    return output.getvalue()


def gps_of(image):
    return dict(image.getexif().get_ifd(ExifTags.IFD.GPSInfo))


def shown(data):
    """The picture as a viewer shows it: rotated as its metadata says."""
    with Image.open(BytesIO(data)) as image:
        return ImageOps.exif_transpose(image).convert("RGB")


def upload(client, user, route, data, name, content_type):
    token = Token.objects.create(
        owner=user, me=f"http://{HOST}/", client_id="https://client.example/", scope="create media"
    )
    file = SimpleUploadedFile(name, data, content_type=content_type)
    if route == "media":
        fields = {"file": file}
    else:
        fields = {"h": "entry", "content": "Look", "mp-channel": "alpha", "photo": file}
    return client.post(reverse(f"indieweb:{route}"), fields, HTTP_AUTHORIZATION=f"Bearer {token.key}")


@pytest.fixture
def stored(monkeypatch):
    """The uploads that reach the storage, as (data, content type), without the Wagtail images made of them."""
    files = []
    save = default_storage.save

    def record(name, content, **kwargs):
        if name.startswith("indieweb/media/"):
            files.append((content.read(), content.content_type))
            content.seek(0)
        return save(name, content, **kwargs)

    monkeypatch.setattr(default_storage, "save", record)
    return files


@pytest.mark.parametrize("route", ["media", "micropub"])
@pytest.mark.parametrize(
    ("image_format", "name", "content_type"),
    [
        ("JPEG", "photo.jpg", "image/jpeg"),
        ("PNG", "photo.png", "image/png"),
        ("WEBP", "photo.webp", "image/webp"),
        ("HEIF", "photo.heic", "image/heic"),
    ],
)
def test_photo_is_stored_without_gps_but_looks_the_same(
    client, blogs, users, stored, route, image_format, name, content_type  # noqa: F811
):
    original = encode(image_format)
    with Image.open(BytesIO(original)) as image:
        assert gps_of(image)[ExifTags.GPS.GPSLatitude] == LATITUDE

    response = upload(client, users["admin"], route, original, name, content_type)

    assert response.status_code == 201
    ((data, stored_type),) = stored
    assert stored_type == content_type
    with Image.open(BytesIO(data)) as image:
        assert gps_of(image) == {}
        assert image.getexif()[MAKE] == "Example"
        assert image.info["icc_profile"] == ICC_PROFILE
    before, after = shown(original), shown(data)
    assert before.size == after.size
    assert max(ImageStat.Stat(ImageChops.difference(before, after)).mean) < 1


@pytest.mark.parametrize("options", [{}, {"xmp": b"<x:xmpmeta><dc:title>My GPS watch</dc:title></x:xmpmeta>"}])
def test_photo_without_gps_is_stored_unchanged(client, blogs, users, stored, options):  # noqa: F811
    original = encode("JPEG", gps=False, **options)

    response = upload(client, users["admin"], "media", original, "photo.jpg", "image/jpeg")

    assert response.status_code == 201
    assert stored == [(original, "image/jpeg")]


def unreadable():
    return encode("JPEG")[:40]


def several_pictures():
    return encode("MPO", save_all=True, append_images=[picture()])


def gps_in_xmp():
    return encode("JPEG", gps=False, xmp=XMP_GPS)


def gps_in_xmp_after_the_png_data():
    chunk = b"iTXt" + b"XML:com.adobe.xmp" + b"\0" * 5 + XMP_GPS
    data = encode("PNG", gps=False)
    end = data.rindex(b"IEND") - 4
    return data[:end] + struct.pack(">I", len(chunk) - 4) + chunk + struct.pack(">I", crc32(chunk)) + data[end:]


def gps_in_gif_xmp():
    return GIF[:-1] + b"\x21\xff\x0bXMP DataXMP" + XMP_GPS + b"\0;"


@pytest.mark.parametrize("route", ["media", "micropub"])
@pytest.mark.parametrize(
    ("build", "name", "content_type"),
    [
        (several_pictures, "photo.jpg", "image/jpeg"),
        (gps_in_xmp, "photo.jpg", "image/jpeg"),
        (gps_in_xmp_after_the_png_data, "photo.png", "image/png"),
    ],
)
def test_photo_loses_a_place_in_xmp_or_in_a_second_picture(
    client, blogs, users, stored, route, build, name, content_type  # noqa: F811
):
    response = upload(client, users["admin"], route, build(), name, content_type)

    assert response.status_code == 201
    ((data, stored_type),) = stored
    assert stored_type == content_type
    assert b"GPSLatitude" not in data and b"12,34.5N" not in data
    with Image.open(BytesIO(data)) as image:
        assert gps_of(image) == {}
        assert getattr(image, "n_frames", 1) == 1


@pytest.mark.parametrize("route", ["media", "micropub"])
@pytest.mark.parametrize(
    ("build", "name", "content_type"),
    [
        (unreadable, "photo.jpg", "image/jpeg"),
        (gps_in_gif_xmp, "photo.gif", "image/gif"),
    ],
)
def test_photo_that_cannot_be_cleaned_is_refused(
    client, blogs, users, stored, route, build, name, content_type  # noqa: F811
):
    response = upload(client, users["admin"], route, build(), name, content_type)

    assert response.status_code == 415
    assert stored == []
    assert not Post.objects.exists()


@pytest.mark.parametrize(
    ("data", "name", "content_type"),
    [
        (GIF, "loop.gif", "image/gif"),
        (b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 16, "clip.mp4", "video/mp4"),
    ],
)
def test_files_that_are_no_photos_are_stored_unchanged(
    client, blogs, users, stored, data, name, content_type  # noqa: F811
):
    response = upload(client, users["admin"], "media", data, name, content_type)

    assert response.status_code == 201
    assert stored == [(data, content_type)]
