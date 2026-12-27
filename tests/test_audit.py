"""Changes made behind the app's back are detected.

These tests play an operator with full database access: they switch off the append-only
trigger, edit rows directly, and expect verification to notice.
"""

import hashlib

import pytest
from django.core.files.base import ContentFile
from django.db import DatabaseError, connection, transaction
from django.urls import reverse

from audit.chain import GENESIS_HASH, event_hash, record
from audit.models import AuditEvent
from inspections import services
from inspections.models import Correction, Inspection, Item, Photo, Signature
from inspections.verification import verify_tenancy
from tenancies.models import Tenancy

pytestmark = pytest.mark.django_db


def problems(tenancy, **options):
    return [text for check in verify_tenancy(tenancy, **options) for text in check.problems]


@pytest.fixture
def tamper():
    """Update or delete audit rows with the trigger switched off."""

    def run(change):
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute("ALTER TABLE audit_auditevent DISABLE TRIGGER audit_append_only")
            change()
            cursor.execute("ALTER TABLE audit_auditevent ENABLE TRIGGER audit_append_only")

    return run


# The log itself


def test_events_form_a_chain(signed, tenancy):
    events = list(tenancy.audit_events.all())
    assert [event.sequence for event in events] == list(range(1, len(events) + 1))
    assert events[0].previous_hash == GENESIS_HASH
    for earlier, later in zip(events, events[1:], strict=False):
        assert later.previous_hash == earlier.hash
    assert [event.action for event in events] == [
        "tenancy_created",
        "invitation_created",
        "member_joined",
        "item_added",
        "photo_added",
        "submitted",
        "signed",
        "signed",
    ]


@pytest.mark.parametrize("change", ["update", "delete"])
def test_database_refuses_to_change_the_log(tenancy, change):
    events = AuditEvent.objects.filter(sequence=1)
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        events.update(action="signed") if change == "update" else events.delete()


def test_refused_action_leaves_no_event(inspection, tenant):
    before = AuditEvent.objects.count()
    with pytest.raises(services.Conflict):
        services.submit(inspection=inspection, user=tenant)
    assert AuditEvent.objects.count() == before


def test_saving_without_a_change_is_not_logged(item, tenant):
    before = AuditEvent.objects.count()
    services.update_item(item=item, user=tenant, version=1, condition="good", note="")
    assert AuditEvent.objects.count() == before


@pytest.mark.django_db(transaction=True)
def test_simultaneous_events_do_not_fork_the_chain(run_together, tenancy, tenant):
    def append():
        with transaction.atomic():
            record(tenancy_id=tenancy.pk, actor=tenant, action="item_added")

    assert run_together(*[append] * 6) == [None] * 6
    assert problems(tenancy) == []


# Verification


def test_untouched_record_passes(signed, tenancy, tenant):
    services.add_correction(item=signed.items.get(), user=tenant, text="Left side")
    assert problems(tenancy) == []


def test_record_passes_at_every_stage(submitted, tenancy, tenant, landlord):
    dispute = services.raise_dispute(item=submitted.items.get(), user=landlord, reason="No")
    assert problems(tenancy) == []
    services.reopen(inspection=submitted, user=tenant)
    assert problems(tenancy) == []
    services.resolve_dispute(dispute=dispute, user=landlord)
    services.submit(inspection=submitted, user=tenant)
    assert problems(tenancy) == []


def test_altered_photo_is_detected(signed, tenancy, make_image):
    photo = Photo.objects.get()
    photo.file.storage.delete(photo.file.name)
    photo.file.storage.save(photo.file.name, ContentFile(make_image(size=(9, 9)).read()))
    assert problems(tenancy) == ["A photo of Kitchen: Sink was altered."]


def test_altered_photo_with_a_matching_new_hash_is_detected(signed, tenancy):
    """Rewriting the stored fingerprint as well does not help: it was signed."""
    photo = Photo.objects.get()
    photo.file.storage.delete(photo.file.name)
    photo.file.storage.save(photo.file.name, ContentFile(b"other"))
    Photo.objects.update(sha256=hashlib.sha256(b"other").hexdigest())
    assert problems(tenancy) == ["Move-in: the contents changed after they were submitted."]


def test_missing_photo_is_detected(signed, tenancy):
    photo = Photo.objects.get()
    photo.file.storage.delete(photo.file.name)
    assert problems(tenancy) == ["A photo of Kitchen: Sink is missing."]


def test_altered_audit_row_is_detected(signed, tenancy, tamper):
    tamper(lambda: AuditEvent.objects.filter(sequence=4).update(payload={"note": "Perfect"}))
    assert "Entry 4 was altered." in problems(tenancy)


def test_altered_audit_row_with_a_recomputed_hash_is_detected(signed, tenancy, tamper):
    event = AuditEvent.objects.get(sequence=4)
    event.payload["note"] = "Perfect"
    event.hash = event_hash(event)
    tamper(event.save)
    assert "Entry 5 does not follow from the one before it." in problems(tenancy)


def test_deleted_audit_row_is_detected(signed, tenancy, tamper):
    tamper(AuditEvent.objects.filter(sequence=4).delete)
    assert "Expected entry 4 but found entry 5." in problems(tenancy)


def test_removing_the_last_signature_event_is_detected(signed, tenancy, tamper):
    tamper(tenancy.audit_events.last().delete)
    assert "Move-in: the signatures differ from the history." in problems(tenancy)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda: Item.objects.update(note="New"), "contents changed"),
        (lambda: Tenancy.objects.update(deposit_paise=1), "contents changed"),
        (lambda: Inspection.objects.update(status="draft"), "status differs"),
        (lambda: Signature.objects.first().delete(), "signatures differ"),
        (lambda: Correction.objects.update(text="New"), "corrections differ"),
    ],
)
def test_direct_database_edits_are_detected(signed, tenancy, tenant, change, expected):
    services.add_correction(item=signed.items.get(), user=tenant, text="Left side")
    change()
    assert any(expected in problem for problem in problems(tenancy))


def test_rebuilt_chain_is_caught_only_by_a_saved_hash(signed, tenancy, tamper):
    """The known limit: a full rewrite looks valid unless a hash was kept elsewhere."""
    saved_hash = tenancy.audit_events.last().hash
    assert problems(tenancy, saved_hash=saved_hash) == []

    def rewrite():
        previous_hash = GENESIS_HASH
        for event in tenancy.audit_events.all():
            if event.sequence == 4:
                event.payload["note"] = "Rewritten"
            event.previous_hash = previous_hash
            event.hash = previous_hash = event_hash(event)
            event.save()

    tamper(rewrite)
    assert problems(tenancy) == []
    assert problems(tenancy, saved_hash=saved_hash) == ["This hash is not part of the history."]


# Pages


def test_verify_button_reports_the_result(client_for, signed, tenancy, landlord):
    client = client_for(landlord)
    url = reverse("tenancy-verify", args=[tenancy.pk])
    assert "No changes detected" in client.post(url).content.decode()
    Item.objects.update(note="New")
    assert "does not match its history" in client.post(url).content.decode()


def test_history_lists_events(client_for, signed, tenancy, tenant):
    page = client_for(tenant).get(reverse("tenancy-history", args=[tenancy.pk]))
    assert "submitted for review:" in page.content.decode()
