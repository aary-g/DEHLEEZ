"""The agreed record: what a signature covers, in one canonical form."""

from audit.chain import digest, timestamp


def record_hash(inspection):
    """Hash everything both sides agree to.

    The version is included, so a page opened before an edit can never sign the result,
    even if a later edit puts the old text back.
    """
    tenancy = inspection.tenancy
    items = inspection.items.prefetch_related("photos").order_by("pk")
    return digest(
        {
            "format": 1,
            "tenancy": {
                "id": str(tenancy.pk),
                "property": tenancy.property_label,
                "deposit_paise": tenancy.deposit_paise,
                "parties": {member.role: member.user_id for member in tenancy.members.all()},
            },
            "inspection": {
                "id": str(inspection.pk),
                "kind": inspection.kind,
                "version": inspection.version,
            },
            "items": [_item_fields(item) for item in items],
        }
    )


def _item_fields(item):
    fields = {
        "id": str(item.pk),
        "room": item.room,
        "name": item.name,
        "condition": item.condition,
        "note": item.note,
        "photos": sorted(
            [str(photo.pk), photo.sha256, photo.uploaded_by_id, timestamp(photo.uploaded_at)]
            for photo in item.photos.all()
        ),
    }
    # Left out when empty, so records signed before move-out existed keep their hash.
    if item.baseline_id:
        fields["baseline"] = str(item.baseline_id)
    return fields
