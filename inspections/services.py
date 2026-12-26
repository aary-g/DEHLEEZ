"""Every change to an inspection's contents goes through these functions.

Each one locks the inspection row first, so an edit can never slip in while another
request is changing the inspection's status.
"""

import hashlib

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.shortcuts import get_object_or_404

from .images import InvalidPhoto, clean_photo
from .models import Inspection, Item, Photo


class InspectionLocked(Exception):
    """The inspection is no longer a draft, so its contents cannot change."""


class DuplicateItem(Exception):
    """The room already has an item with this name."""


def _lock_draft(inspection_id):
    inspection = Inspection.objects.select_for_update().get(pk=inspection_id)
    if not inspection.is_editable:
        raise InspectionLocked
    return inspection


def _lock_item(item):
    """Lock the item's inspection, then re-read the item in case it was just deleted."""
    _lock_draft(item.inspection_id)
    return get_object_or_404(Item, pk=item.pk)


@transaction.atomic
def add_item(*, inspection, room, name, condition, note=""):
    inspection = _lock_draft(inspection.pk)
    # Reuse the existing spelling so "kitchen" joins "Kitchen".
    existing = inspection.items.filter(room__iexact=room).first()
    room = existing.room if existing else room
    if inspection.items.filter(room__iexact=room, name__iexact=name).exists():
        raise DuplicateItem(f"{room} already has “{name}”.")
    return Item.objects.create(
        inspection=inspection, room=room, name=name, condition=condition, note=note
    )


@transaction.atomic
def update_item(*, item, condition, note):
    item = _lock_item(item)
    item.condition = condition
    item.note = note
    item.save(update_fields=["condition", "note"])
    return item


@transaction.atomic
def delete_item(*, item):
    item = _lock_item(item)
    files = [photo.file for photo in item.photos.all()]
    item.delete()
    transaction.on_commit(lambda: _delete_files(files))


def add_photo(*, item, upload, user):
    """Clean, hash and store a photo. The hash covers the exact bytes that are stored."""
    content = clean_photo(upload)  # Slow, so done before taking the lock.
    photo = Photo(item=item, uploaded_by=user, sha256=hashlib.sha256(content).hexdigest())
    try:
        with transaction.atomic():
            item = _lock_item(item)
            if item.photos.count() >= settings.PHOTO_MAX_PER_ITEM:
                raise InvalidPhoto(f"An item can have {settings.PHOTO_MAX_PER_ITEM} photos.")
            photo.file.save("photo.jpg", ContentFile(content), save=False)
            photo.save()
    except Exception:
        if photo.file:
            _delete_files([photo.file])
        raise
    return photo


@transaction.atomic
def delete_photo(*, photo):
    _lock_draft(photo.item.inspection_id)
    file = photo.file
    photo.delete()
    transaction.on_commit(lambda: _delete_files([file]))


def _delete_files(files):
    for file in files:
        file.storage.delete(file.name)
