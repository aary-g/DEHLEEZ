"""Proposing and answering deductions, once both sides have signed the move-out record."""

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum

from audit import chain
from audit.models import AuditEvent
from inspections.models import Inspection
from tenancies.models import Role

from .models import Deduction

Action = AuditEvent.Action
Status = Deduction.Status


class DeductionRefused(Exception):
    """The deduction cannot be made or changed. The message is safe to show."""


def _require_role(tenancy, user, role):
    if not tenancy.members.filter(user=user, role=role).exists():
        raise PermissionDenied


def _lock(deduction):
    """Lock the move-out inspection, which every deduction change in a tenancy shares."""
    Inspection.objects.select_for_update().get(pk=deduction.item.inspection_id)
    return Deduction.objects.select_related("item__inspection__tenancy").get(pk=deduction.pk)


def _log(deduction, user, action):
    """Log the full state, so verification can compare the stored row with the last event."""
    chain.record(
        tenancy_id=deduction.item.inspection.tenancy_id,
        actor=user,
        action=action,
        deduction=deduction.pk,
        subject=str(deduction.item),
        **logged_fields(deduction),
    )


def logged_fields(deduction):
    return {
        "item": str(deduction.item_id),
        "amount_paise": deduction.amount_paise,
        "reason": deduction.reason,
        "status": deduction.status,
        "response": deduction.response,
    }


@transaction.atomic
def propose_deduction(*, item, user, amount_paise, reason):
    inspection = Inspection.objects.select_for_update().get(pk=item.inspection_id)
    tenancy = inspection.tenancy
    _require_role(tenancy, user, Role.LANDLORD)
    if inspection.kind != Inspection.Kind.MOVE_OUT or not inspection.is_signed:
        raise DeductionRefused("Both sides must sign the move-out inspection first.")
    active = Deduction.objects.for_tenancy(tenancy).active()
    if active.filter(item=item).exists():
        raise DeductionRefused(f"{item} already has a deduction. Withdraw it to change it.")
    total = active.aggregate(total=Sum("amount_paise"))["total"] or 0
    if total + amount_paise > tenancy.deposit_paise:
        raise DeductionRefused("Deductions cannot add up to more than the deposit.")

    deduction = Deduction.objects.create(
        item=item, amount_paise=amount_paise, reason=reason, proposed_by=user
    )
    _log(deduction, user, Action.DEDUCTION_PROPOSED)
    return deduction


@transaction.atomic
def _change_status(deduction, user, role, status, action, response=None):
    deduction = _lock(deduction)
    _require_role(deduction.item.inspection.tenancy, user, role)
    if not deduction.can_become(status):
        current = deduction.get_status_display().lower()
        raise DeductionRefused(f"This deduction is {current}, so that is not possible now.")
    deduction.status = status
    if response is not None:
        deduction.response = response
    deduction.save(update_fields=["status", "response"])
    _log(deduction, user, action)
    return deduction


def accept_deduction(*, deduction, user):
    return _change_status(deduction, user, Role.TENANT, Status.ACCEPTED, Action.DEDUCTION_ACCEPTED)


def dispute_deduction(*, deduction, user, response):
    return _change_status(
        deduction, user, Role.TENANT, Status.DISPUTED, Action.DEDUCTION_DISPUTED, response
    )


def withdraw_deduction(*, deduction, user):
    return _change_status(
        deduction, user, Role.LANDLORD, Status.WITHDRAWN, Action.DEDUCTION_WITHDRAWN
    )
