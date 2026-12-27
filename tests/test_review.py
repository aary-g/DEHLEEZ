"""Submitting, disputing, signing and correcting an inspection."""

import pytest
from django.contrib.messages import get_messages
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from inspections import services
from inspections.models import Correction, Inspection
from inspections.record import record_hash
from tenancies.models import Role
from tenancies.services import create_tenancy

pytestmark = pytest.mark.django_db

Status = Inspection.Status


def status_of(inspection):
    return Inspection.objects.get(pk=inspection.pk).status


def sign(inspection, user, seen_hash=None):
    services.sign(inspection=inspection, user=user, seen_hash=seen_hash or record_hash(inspection))


def edit(inspection, user, note):
    item = inspection.items.get()
    services.update_item(
        item=item, user=user, version=item.version, condition=item.condition, note=note
    )


# Status changes


@pytest.mark.parametrize(
    ("start", "allowed"),
    [
        (Status.DRAFT, {Status.SUBMITTED}),
        (Status.SUBMITTED, {Status.DRAFT, Status.SIGNED}),
        (Status.SIGNED, set()),
    ],
)
def test_allowed_status_changes(start, allowed):
    inspection = Inspection(status=start)
    assert {status for status in Status if inspection.can_become(status)} == allowed


def test_empty_inspection_cannot_be_submitted(inspection, tenant):
    with pytest.raises(services.Conflict, match="at least one item"):
        services.submit(inspection=inspection, user=tenant)


def test_cannot_submit_before_the_other_side_joins(tenant):
    tenancy = create_tenancy(user=tenant, property_label="Solo", deposit_paise=0, role=Role.TENANT)
    inspection = tenancy.inspections.get()
    services.add_item(inspection=inspection, user=tenant, room="A", name="B", condition="good")
    with pytest.raises(services.Conflict, match="Both sides"):
        services.submit(inspection=inspection, user=tenant)


def test_signed_inspection_is_final(signed, tenant):
    item = signed.items.get()
    attempts = [
        lambda: services.reopen(inspection=signed, user=tenant),
        lambda: services.submit(inspection=signed, user=tenant),
        lambda: services.raise_dispute(item=item, user=tenant, reason="Late"),
        lambda: edit(signed, tenant, "Changed"),
        lambda: services.delete_item(item=item, user=tenant),
    ]
    for attempt in attempts:
        with pytest.raises(services.Conflict):
            attempt()
    assert status_of(signed) == Status.SIGNED
    assert signed.signatures.count() == 2


# Signing


def test_both_signatures_are_needed(submitted, tenant, landlord):
    sign(submitted, tenant)
    assert status_of(submitted) == Status.SUBMITTED
    sign(submitted, landlord)
    assert status_of(submitted) == Status.SIGNED
    assert len(set(submitted.signatures.values_list("record_hash"))) == 1


def test_one_person_cannot_sign_for_both(submitted, tenant):
    sign(submitted, tenant)
    sign(submitted, tenant)
    assert submitted.signatures.count() == 1
    assert status_of(submitted) == Status.SUBMITTED


def test_draft_cannot_be_signed(inspection, item, tenant):
    with pytest.raises(services.Conflict):
        sign(inspection, tenant)


def test_non_member_cannot_sign(submitted, outsider):
    with pytest.raises(PermissionDenied):
        sign(submitted, outsider)


def test_stale_signature_is_rejected(client_for, submitted, tenant, landlord):
    """The landlord opens the record, the tenant changes it, then the landlord signs."""
    client = client_for(landlord)
    page = client.get(reverse("inspection-detail", args=[submitted.pk]))
    seen_hash = page.context["record_hash"]

    services.reopen(inspection=submitted, user=tenant)
    edit(submitted, tenant, "Chip near the tap")
    services.submit(inspection=submitted, user=tenant)

    url = reverse("inspection-sign", args=[submitted.pk])
    response = client.post(url, {"record_hash": seen_hash})
    assert "changed after you opened it" in str(next(iter(get_messages(response.wsgi_request))))
    assert not submitted.signatures.exists()


def test_signature_is_stale_even_if_the_old_text_is_restored(submitted, tenant, landlord):
    seen_hash = record_hash(submitted)
    services.reopen(inspection=submitted, user=tenant)
    edit(submitted, tenant, "Something else")
    edit(submitted, tenant, "")
    services.submit(inspection=submitted, user=tenant)
    with pytest.raises(services.StaleRecord):
        sign(submitted, landlord, seen_hash)


def test_reopening_clears_signatures(submitted, tenant, landlord):
    sign(submitted, tenant)
    services.reopen(inspection=submitted, user=landlord)
    assert not submitted.signatures.exists()
    assert status_of(submitted) == Status.DRAFT


@pytest.mark.django_db(transaction=True)
def test_simultaneous_signatures_complete_the_record(run_together, submitted, tenant, landlord):
    results = run_together(lambda: sign(submitted, tenant), lambda: sign(submitted, landlord))
    assert results == [None, None]
    assert status_of(submitted) == Status.SIGNED


@pytest.mark.django_db(transaction=True)
def test_signing_while_the_other_side_reopens(run_together, submitted, tenant, landlord):
    """Either order is fine, but a signature must never survive on a reopened record."""
    run_together(
        lambda: sign(submitted, tenant),
        lambda: services.reopen(inspection=submitted, user=landlord),
    )
    assert status_of(submitted) == Status.DRAFT
    assert not submitted.signatures.exists()


# Disputes


def test_dispute_clears_signatures_and_blocks_signing(submitted, tenant, landlord):
    sign(submitted, tenant)
    dispute = services.raise_dispute(
        item=submitted.items.get(), user=landlord, reason="It was not chipped"
    )
    assert not submitted.signatures.exists()
    with pytest.raises(services.Conflict, match="dispute"):
        sign(submitted, tenant)

    with pytest.raises(PermissionDenied):
        services.resolve_dispute(dispute=dispute, user=tenant)
    services.resolve_dispute(dispute=dispute, user=landlord)
    sign(submitted, tenant)
    sign(submitted, landlord)
    assert status_of(submitted) == Status.SIGNED


def test_item_has_one_open_dispute_at_a_time(submitted, tenant, landlord):
    item = submitted.items.get()
    services.raise_dispute(item=item, user=landlord, reason="No")
    with pytest.raises(services.Conflict, match="already"):
        services.raise_dispute(item=item, user=tenant, reason="Yes")


def test_disputed_item_cannot_be_quietly_deleted(submitted, tenant, landlord):
    item = submitted.items.get()
    services.raise_dispute(item=item, user=landlord, reason="No")
    services.reopen(inspection=submitted, user=tenant)
    with pytest.raises(services.Conflict, match="Resolve"):
        services.delete_item(item=item, user=tenant)


def test_dispute_needs_a_reason(client_for, submitted, tenant):
    item = submitted.items.get()
    client_for(tenant).post(reverse("dispute-create", args=[item.pk]), {"reason": "  "})
    assert item.open_dispute is None


# Corrections


def test_correction_is_linked_and_leaves_the_record_alone(client_for, signed, landlord):
    before = record_hash(signed)
    item = signed.items.get()
    url = reverse("correction-create", args=[item.pk])
    page = client_for(landlord).post(url, {"text": "The chip is on the left"}, follow=True)
    assert "The chip is on the left" in page.content.decode()
    assert item.corrections.get().author == landlord
    assert record_hash(signed) == before
    assert status_of(signed) == Status.SIGNED


def test_corrections_need_a_signed_record(submitted, tenant):
    with pytest.raises(services.Conflict):
        services.add_correction(item=submitted.items.get(), user=tenant, text="Early")
    assert not Correction.objects.exists()


# Pages


def test_whole_review_through_the_pages(client_for, inspection, item, tenant, landlord):
    page_url = reverse("inspection-detail", args=[inspection.pk])
    client_for(tenant).post(reverse("inspection-submit", args=[inspection.pk]))
    for user in (tenant, landlord):
        client = client_for(user)
        seen_hash = client.get(page_url).context["record_hash"]
        client.post(reverse("inspection-sign", args=[inspection.pk]), {"record_hash": seen_hash})
    page = client_for(tenant).get(page_url).content.decode()
    assert "can no longer change" in page
    assert reverse("inspection-reopen", args=[inspection.pk]) not in page
