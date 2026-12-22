"""Remove the GPS position from photos uploaded through Micropub (``INDIEWEB_MEDIA_SANITIZER``).

Uploads are publicly readable. Wagtail images are cleaned by django-cast; Micropub
uploads go straight to the storage, so they are cleaned here with the same function.
"""

from cast.image_metadata import sanitize_upload
from django.core.files.base import File
from django.core.files.uploadedfile import UploadedFile
from PIL import Image

# The XMP field that photo editors write, stored as plain text in every image format.
XMP_POSITION = b"GPSLatitude"


def remove_gps(upload: UploadedFile) -> File:
    """Return ``upload`` without GPS position; raise ``ValueError`` for a photo that cannot be cleaned."""
    content_type = (upload.content_type or "").lower()
    if content_type.startswith(("audio/", "video/")):
        return upload
    photo: File = upload
    # sanitize_upload removes the position from EXIF, which GIF does not have.
    if not content_type.startswith("image/gif"):
        try:
            photo = sanitize_upload(upload)
        except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValueError("The photo cannot be read") from exc
    photo.seek(0)
    if XMP_POSITION in photo.read():
        raise ValueError("The photo names its GPS position in XMP")
    photo.seek(0)
    return photo
