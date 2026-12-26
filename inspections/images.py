"""Turn an untrusted upload into a clean JPEG that is safe to store and hash."""

import io

from django.conf import settings
from PIL import Image, ImageCms, ImageOps

# Many phones write multi-picture JPEGs, which Pillow reports as MPO.
ACCEPTED_FORMATS = {"JPEG", "MPO", "PNG", "WEBP"}


class InvalidPhoto(Exception):
    """The upload was refused. The message is safe to show."""


def clean_photo(upload):
    """Validate an uploaded file and return JPEG bytes that carry no metadata.

    The type is decided by decoding the content, never by filename or Content-Type.
    Only pixels are copied to the output, so EXIF, GPS, XMP and comments are left behind.
    """
    if upload.size > settings.PHOTO_MAX_BYTES:
        limit = settings.PHOTO_MAX_BYTES // (1024 * 1024)
        raise InvalidPhoto(f"Photos must be {limit} MB or smaller.")

    try:
        with Image.open(upload, formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.format not in ACCEPTED_FORMATS:
                raise InvalidPhoto("Use a JPEG, PNG or WebP photo.")
            # The header gives the dimensions, so this runs before any pixels are decoded.
            if image.width * image.height > settings.PHOTO_MAX_PIXELS:
                raise InvalidPhoto("This photo has too many pixels.")
            pixels = _to_srgb(ImageOps.exif_transpose(image))
    except InvalidPhoto:
        raise
    except Exception as error:  # Pillow raises many types for malformed files.
        raise InvalidPhoto("This file is not a readable JPEG, PNG or WebP photo.") from error

    pixels.info = {}
    output = io.BytesIO()
    pixels.save(output, "JPEG", quality=90, optimize=True)
    return output.getvalue()


def _to_srgb(image):
    """Bake the colour profile into the pixels, since the profile itself is dropped."""
    profile = image.info.get("icc_profile")
    if image.mode != "RGB":
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    if profile:
        try:
            source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            image = ImageCms.profileToProfile(image, source, ImageCms.createProfile("sRGB"))
        except (ImageCms.PyCMSError, OSError):
            pass  # A broken or non-RGB profile only costs colour accuracy.
    return image
