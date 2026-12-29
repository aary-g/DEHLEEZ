"""Starting the move-out and comparing it with the move-in."""

import pytest
from django.urls import reverse

from inspections import services
from inspections.models import Inspection
from inspections.record import record_hash
from inspections.verification import verify_tenancy
from settlement.comparison import compare

pytestmark = pytest.mark.django_db


def rows_by_name(tenancy):
    return {row.item.name: row for _, rows in compare(tenancy) for row in rows}


def test_move_out_starts_as_a_linked_copy(client_for, signed, tenancy, tenant):
    before = signed.items.get()
    response = client_for(tenant).post(reverse("move-out-start", args=[tenancy.pk]))
    move_out = tenancy.inspections.get(kind=Inspection.Kind.MOVE_OUT)
    assert response.url == reverse("inspection-detail", args=[move_out.pk])

    item = move_out.items.get()
    assert item.baseline == before
    assert (item.room, item.name, item.condition) == ("Kitchen", "Sink", before.condition)
    assert not item.photos.exists(), "move-in photos must not pass as move-out evidence"


def test_move_out_needs_a_signed_move_in(submitted, tenancy, tenant):
    with pytest.raises(services.Conflict, match="move-in"):
        services.start_move_out(tenancy=tenancy, user=tenant)


@pytest.mark.django_db(transaction=True)
def test_starting_twice_at_once_makes_one_move_out(run_together, signed, tenancy, tenant, landlord):
    results = run_together(
        lambda: services.start_move_out(tenancy=tenancy, user=tenant),
        lambda: services.start_move_out(tenancy=tenancy, user=landlord),
    )
    assert results[0] == results[1]
    assert results[0].items.count() == 1


def test_editing_the_move_out_leaves_the_move_in_alone(signed, moved_out):
    assert signed.items.get().condition == "good"
    assert signed.signatures.first().record_hash == record_hash(signed)


def test_comparison_shows_changed_added_and_removed_items(signed, tenancy, tenant):
    move_out = services.start_move_out(tenancy=tenancy, user=tenant)
    services.add_item(inspection=move_out, user=tenant, room="Hall", name="Lamp", condition="good")
    sink = move_out.items.get(name="Sink")
    services.update_item(item=sink, user=tenant, version=1, condition="worn", note="")
    rows = rows_by_name(tenancy)
    assert rows["Sink"].condition_changed
    assert rows["Lamp"].before is None

    services.delete_item(item=sink, user=tenant)
    assert rows_by_name(tenancy)["Sink"].after is None


def test_item_added_back_is_compared_again(signed, tenancy, tenant):
    move_out = services.start_move_out(tenancy=tenancy, user=tenant)
    services.delete_item(item=move_out.items.get(), user=tenant)
    services.add_item(
        inspection=move_out, user=tenant, room="kitchen", name="SINK", condition="worn"
    )
    (row,) = rows_by_name(tenancy).values()
    assert row.before and row.after


def test_verification_covers_the_move_out(moved_out, tenancy):
    assert all(check.passed for check in verify_tenancy(tenancy))
    moved_out.items.update(baseline=None)
    assert not all(check.passed for check in verify_tenancy(tenancy))
