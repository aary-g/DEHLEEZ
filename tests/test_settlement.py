"""Deductions, the running totals and the report."""

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from inspections.verification import verify_tenancy
from settlement import services
from settlement.comparison import deposit_totals
from settlement.models import Deduction
from settlement.services import DeductionRefused

pytestmark = pytest.mark.django_db

Status = Deduction.Status


def propose(item, user, rupees=1_000):
    return services.propose_deduction(
        item=item, user=user, amount_paise=rupees * 100, reason="Repair"
    )


def test_amount_is_stored_in_paise(client_for, moved_out, landlord):
    url = reverse("deduction-create", args=[moved_out.items.get().pk])
    client_for(landlord).post(url, {"amount_paise": "1500.50", "reason": "New tap"})
    assert Deduction.objects.get().amount_paise == 1_500_50


@pytest.mark.parametrize("amount", ["0", "-5", "1.234", "", "NaN"])
def test_invalid_amount_is_refused(client_for, moved_out, landlord, amount):
    url = reverse("deduction-create", args=[moved_out.items.get().pk])
    client_for(landlord).post(url, {"amount_paise": amount, "reason": "New tap"})
    assert not Deduction.objects.exists()


def test_deductions_need_a_signed_move_out(signed, landlord):
    with pytest.raises(DeductionRefused, match="move-out"):
        propose(signed.items.get(), landlord)


def test_each_side_can_only_play_its_own_part(deduction, tenant, landlord):
    with pytest.raises(PermissionDenied):
        propose(deduction.item, tenant)
    with pytest.raises(PermissionDenied):
        services.accept_deduction(deduction=deduction, user=landlord)
    with pytest.raises(PermissionDenied):
        services.dispute_deduction(deduction=deduction, user=landlord, response="No")
    with pytest.raises(PermissionDenied):
        services.withdraw_deduction(deduction=deduction, user=tenant)


def test_accepted_deduction_is_final(deduction, tenant, landlord):
    services.accept_deduction(deduction=deduction, user=tenant)
    with pytest.raises(DeductionRefused):
        services.dispute_deduction(deduction=deduction, user=tenant, response="No")
    with pytest.raises(DeductionRefused):
        services.withdraw_deduction(deduction=deduction, user=landlord)


def test_disputed_deduction_can_be_replaced(deduction, tenant, landlord):
    services.dispute_deduction(deduction=deduction, user=tenant, response="Too much")
    with pytest.raises(DeductionRefused, match="already"):
        propose(deduction.item, landlord)
    services.withdraw_deduction(deduction=deduction, user=landlord)
    assert propose(deduction.item, landlord).status == Status.PROPOSED


def test_dispute_needs_a_reason(client_for, deduction, tenant):
    client_for(tenant).post(reverse("deduction-dispute", args=[deduction.pk]), {"response": " "})
    deduction.refresh_from_db()
    assert deduction.status == Status.PROPOSED


def test_deductions_cannot_exceed_the_deposit(moved_out, landlord):
    with pytest.raises(DeductionRefused, match="deposit"):
        propose(moved_out.items.get(), landlord, rupees=50_001)
    propose(moved_out.items.get(), landlord, rupees=50_000)


@pytest.mark.django_db(transaction=True)
def test_accepting_while_the_landlord_withdraws(run_together, deduction, tenant, landlord):
    results = run_together(
        lambda: services.accept_deduction(deduction=deduction, user=tenant),
        lambda: services.withdraw_deduction(deduction=deduction, user=landlord),
    )
    assert sorted(type(result).__name__ for result in results) == ["Deduction", "DeductionRefused"]


def test_totals_follow_each_answer(deduction, tenancy, tenant, landlord):
    def totals():
        result = deposit_totals(tenancy)
        return result.accepted, result.unsettled, result.refund

    assert totals() == (0, 2_000_00, 48_000_00)
    services.dispute_deduction(deduction=deduction, user=tenant, response="Too much")
    assert totals() == (0, 2_000_00, 48_000_00)
    services.accept_deduction(deduction=deduction, user=tenant)
    assert totals() == (2_000_00, 0, 48_000_00)


@pytest.mark.parametrize(
    "change",
    [
        lambda: Deduction.objects.update(amount_paise=1),
        lambda: Deduction.objects.update(status=Status.ACCEPTED),
        lambda: Deduction.objects.all().delete(),
    ],
)
def test_direct_changes_to_deductions_are_detected(deduction, tenancy, tenant, change):
    services.dispute_deduction(deduction=deduction, user=tenant, response="Too much")
    assert all(check.passed for check in verify_tenancy(tenancy))
    change()
    failed = [check.name for check in verify_tenancy(tenancy) if not check.passed]
    assert failed == ["Deductions match the history"]


def test_report_has_what_a_reader_needs(client_for, deduction, tenancy, tenant):
    services.dispute_deduction(deduction=deduction, user=tenant, response="It was old")
    page = client_for(tenant).get(reverse("tenancy-report", args=[tenancy.pk])).content.decode()
    signature = deduction.item.inspection.signatures.first()
    for text in (
        "₹50,000",
        "₹48,000",
        "Condition changed",
        "Cracked",
        "It was old",
        signature.record_hash,
        tenancy.audit_events.last().hash,
        "not legal proof",
    ):
        assert text in page


def test_unsigned_report_says_so(client_for, submitted, tenancy, tenant):
    page = client_for(tenant).get(reverse("tenancy-report", args=[tenancy.pk]))
    assert "Not signed by both sides" in page.content.decode()
