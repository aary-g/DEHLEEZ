"""Every change to an inspection goes through these functions.

Each one locks the inspection row, checks that its status allows the change, and writes an
audit event in the same transaction. Either all of it happens or none of it does.
"""

import hashlib

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from audit import chain
from audit.models import AuditEvent

from .images import InvalidPhoto, clean_photo
from .models import Correction, Dispute, Inspection, Item, Photo, Signature
from .record import record_hash

Action = AuditEvent.Action
Status = Inspection.Status


class DuplicateItem(Exception):
    """The room already has an item with this name."""


class Conflict(Exception):
    """The inspection's current state does not allow this. The message is safe to show."""

    def __init__(self, message, inspection):
        super().__init__(message)
        self.inspection_id = inspection.pk


class InspectionLocked(Conflict):
    """The inspection is no longer a draft, so its contents cannot change."""


class StaleItem(Conflict):
    """The item changed after the user loaded it."""


class StaleRecord(Conflict):
    """The record changed after the user opened it for signing."""


# Shared steps


def _lock(inspection_id):
    return Inspection.objects.select_for_update().get(pk=inspection_id)


def _lock_draft(inspection_id):
    inspection = _lock(inspection_id)
    if not inspection.is_editable:
        raise InspectionLocked("This inspection is no longer a draft. Reload the page.", inspection)
    return inspection


def _change_status(inspection, status):
    if not inspection.can_become(status):
        current = inspection.get_status_display().lower()
        raise Conflict(f"This inspection is {current}, so that is not possible now.", inspection)
    inspection.status = status
    inspection.save(update_fields=["status"])


def _bump_version(inspection):
    inspection.version += 1
    inspection.save(update_fields=["version"])


def _log(inspection, user, action, **payload):
    payload["inspection"] = str(inspection.pk)
    payload.setdefault("subject", f"{inspection.get_kind_display()} inspection")
    chain.record(tenancy_id=inspection.tenancy_id, actor=user, action=action, **payload)


def _log_item(inspection, user, action, item, **payload):
    _log(inspection, user, action, item=str(item.pk), subject=str(item), **payload)


# Starting the move-out


@transaction.atomic
def start_move_out(*, tenancy, user):
    """Copy the signed move-in checklist into a new draft. Notes and photos start empty."""
    move_in = tenancy.inspections.select_for_update().get(kind=Inspection.Kind.MOVE_IN)
    if not move_in.is_signed:
        raise Conflict("Both sides must sign the move-in inspection first.", move_in)
    move_out, created = Inspection.objects.get_or_create(
        tenancy=tenancy, kind=Inspection.Kind.MOVE_OUT
    )
    if not created:
        return move_out
    # Saved one by one, because the order of items is the order they were created in.
    for item in move_in.items.all():
        Item.objects.create(
            inspection=move_out,
            baseline=item,
            room=item.room,
            name=item.name,
            condition=item.condition,
        )
    _log(move_out, user, Action.MOVE_OUT_STARTED)
    return move_out


# Contents, while the inspection is a draft


@transaction.atomic
def add_item(*, inspection, user, room, name, condition, note=""):
    inspection = _lock_draft(inspection.pk)
    # Reuse the existing spelling so "kitchen" joins "Kitchen".
    existing = inspection.items.filter(room__iexact=room).first()
    room = existing.room if existing else room
    if inspection.items.filter(room__iexact=room, name__iexact=name).exists():
        raise DuplicateItem(f"{room} already has “{name}”.")
    item = Item.objects.create(
        inspection=inspection,
        baseline=_find_baseline(inspection, room, name),
        room=room,
        name=name,
        condition=condition,
        note=note,
    )
    _bump_version(inspection)
    _log_item(inspection, user, Action.ITEM_ADDED, item, condition=condition, note=note)
    return item


def _find_baseline(inspection, room, name):
    """Relink an item that was deleted from the move-out checklist and added again."""
    if inspection.kind != Inspection.Kind.MOVE_OUT:
        return None
    return Item.objects.filter(
        inspection__tenancy=inspection.tenancy_id,
        inspection__kind=Inspection.Kind.MOVE_IN,
        room__iexact=room,
        name__iexact=name,
    ).first()


@transaction.atomic
def update_item(*, item, user, version, condition, note):
    """Save an edit, unless someone else saved the item since this user loaded it."""
    inspection = _lock_draft(item.inspection_id)
    item = get_object_or_404(Item, pk=item.pk)
    if (item.condition, item.note) == (condition, note):
        return item
    if item.version != version:
        raise StaleItem(
            f"{item} was changed by someone else, so your last edit was not saved. "
            "Reload the page to see their version.",
            inspection,
        )
    before = {"condition": item.condition, "note": item.note}
    item.condition = condition
    item.note = note
    item.version += 1
    item.save(update_fields=["condition", "note", "version"])
    _bump_version(inspection)
    after = {"condition": condition, "note": note}
    _log_item(inspection, user, Action.ITEM_UPDATED, item, before=before, after=after)
    return item


@transaction.atomic
def delete_item(*, item, user):
    inspection = _lock_draft(item.inspection_id)
    item = get_object_or_404(Item, pk=item.pk)
    if item.open_dispute:
        raise Conflict("Resolve the dispute on this item before deleting it.", inspection)
    files = [photo.file for photo in item.photos.all()]
    _log_item(inspection, user, Action.ITEM_DELETED, item)
    item.delete()
    _bump_version(inspection)
    transaction.on_commit(lambda: _delete_files(files))


def add_photo(*, item, upload, user):
    """Clean, hash and store a photo. The hash covers the exact bytes that are stored."""
    content = clean_photo(upload)  # Slow, so done before taking the lock.
    photo = Photo(item=item, uploaded_by=user, sha256=hashlib.sha256(content).hexdigest())
    try:
        with transaction.atomic():
            inspection = _lock_draft(item.inspection_id)
            item = get_object_or_404(Item, pk=item.pk)
            if item.photos.count() >= settings.PHOTO_MAX_PER_ITEM:
                raise InvalidPhoto(f"An item can have {settings.PHOTO_MAX_PER_ITEM} photos.")
            photo.file.save("photo.jpg", ContentFile(content), save=False)
            photo.save()
            _bump_version(inspection)
            _log_item(
                inspection,
                user,
                Action.PHOTO_ADDED,
                item,
                photo=str(photo.pk),
                sha256=photo.sha256,
            )
    except Exception:
        if photo.file:
            _delete_files([photo.file])
        raise
    return photo


@transaction.atomic
def delete_photo(*, photo, user):
    inspection = _lock_draft(photo.item.inspection_id)
    photo = get_object_or_404(Photo.objects.select_related("item"), pk=photo.pk)
    file = photo.file
    _log_item(
        inspection,
        user,
        Action.PHOTO_DELETED,
        photo.item,
        photo=str(photo.pk),
        sha256=photo.sha256,
    )
    photo.delete()
    _bump_version(inspection)
    transaction.on_commit(lambda: _delete_files([file]))


def _delete_files(files):
    for file in files:
        file.storage.delete(file.name)


# Review and signing


@transaction.atomic
def submit(*, inspection, user):
    """Freeze the contents so that both sides review the same record."""
    inspection = _lock(inspection.pk)
    if inspection.tenancy.members.count() < 2:
        raise Conflict("Both sides must join before you can submit.", inspection)
    if not inspection.items.exists():
        raise Conflict("Add at least one item before you submit.", inspection)
    _change_status(inspection, Status.SUBMITTED)
    _log(inspection, user, Action.SUBMITTED, record_hash=record_hash(inspection))


@transaction.atomic
def reopen(*, inspection, user):
    """Go back to a draft. Earlier signatures no longer apply, so they are removed."""
    inspection = _lock(inspection.pk)
    _change_status(inspection, Status.DRAFT)
    _bump_version(inspection)
    cleared, _ = inspection.signatures.all().delete()
    _log(inspection, user, Action.REOPENED, signatures_cleared=cleared)


@transaction.atomic
def raise_dispute(*, item, user, reason):
    inspection = _lock(item.inspection_id)
    if not inspection.is_submitted:
        raise Conflict("Items can be disputed only while a record is under review.", inspection)
    if item.open_dispute:
        raise Conflict("This item is already disputed.", inspection)
    dispute = Dispute.objects.create(item=item, raised_by=user, reason=reason)
    cleared, _ = inspection.signatures.all().delete()
    _log_item(
        inspection,
        user,
        Action.DISPUTE_RAISED,
        item,
        dispute=dispute.pk,
        reason=reason,
        signatures_cleared=cleared,
    )
    return dispute


@transaction.atomic
def resolve_dispute(*, dispute, user):
    """Only the person who objected can say that the objection is settled."""
    inspection = _lock(dispute.item.inspection_id)
    dispute = get_object_or_404(Dispute.objects.select_related("item"), pk=dispute.pk)
    if dispute.raised_by_id != user.pk:
        raise PermissionDenied
    if dispute.resolved_at:
        return
    dispute.resolved_at = timezone.now()
    dispute.save(update_fields=["resolved_at"])
    _log_item(inspection, user, Action.DISPUTE_RESOLVED, dispute.item, dispute=dispute.pk)


@transaction.atomic
def sign(*, inspection, user, seen_hash):
    """Sign the record the user saw. The second matching signature makes it final."""
    inspection = _lock(inspection.pk)
    if not inspection.is_submitted:
        raise Conflict("This inspection is not open for signing.", inspection)
    if not inspection.tenancy.members.filter(user=user).exists():
        raise PermissionDenied
    current_hash = record_hash(inspection)
    if seen_hash != current_hash:
        raise StaleRecord(
            "The record changed after you opened it. Review it again before signing.", inspection
        )
    if Dispute.objects.filter(item__inspection=inspection, resolved_at=None).exists():
        raise Conflict("Resolve every dispute before signing.", inspection)
    if inspection.signatures.filter(user=user).exists():
        return

    Signature.objects.create(inspection=inspection, user=user, record_hash=current_hash)
    complete = inspection.signatures.filter(record_hash=current_hash).count() == 2
    if complete:
        _change_status(inspection, Status.SIGNED)
    _log(inspection, user, Action.SIGNED, record_hash=current_hash, complete=complete)


@transaction.atomic
def add_correction(*, item, user, text):
    """Attach a remark to a signed item without touching what was signed."""
    inspection = _lock(item.inspection_id)
    if not inspection.is_signed:
        raise Conflict("Corrections are for signed records. Edit the draft instead.", inspection)
    correction = Correction.objects.create(item=item, author=user, text=text)
    _log_item(
        inspection,
        user,
        Action.CORRECTION_ADDED,
        item,
        correction=str(correction.pk),
        text=text,
    )
    return correction
