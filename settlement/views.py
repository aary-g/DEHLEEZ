from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from inspections.models import Inspection, Item
from inspections.record import record_hash
from tenancies.models import Tenancy

from . import services
from .comparison import compare, deposit_totals
from .forms import ProposalForm, ResponseForm
from .models import Deduction


def _context(tenancy, user):
    return {
        "tenancy": tenancy,
        "role": tenancy.members.get(user=user).role,
        "rooms": compare(tenancy),
        "totals": deposit_totals(tenancy),
        "move_out": tenancy.inspections.filter(kind=Inspection.Kind.MOVE_OUT).first(),
    }


@require_GET
def comparison(request, tenancy_id):
    tenancy = get_object_or_404(Tenancy.objects.for_user(request.user), pk=tenancy_id)
    return render(request, "settlement/comparison.html", _context(tenancy, request.user))


@require_GET
def report(request, tenancy_id):
    """A printable page. It shows whatever exists so far and says what is not signed."""
    tenancy = get_object_or_404(Tenancy.objects.for_user(request.user), pk=tenancy_id)
    inspections = tenancy.inspections.prefetch_related("signatures__user")
    context = _context(tenancy, request.user) | {
        "members": tenancy.members.select_related("user").order_by("role"),
        "records": [(inspection, record_hash(inspection)) for inspection in inspections],
        "latest_event": tenancy.audit_events.last(),
        "generated_at": timezone.now(),
    }
    return render(request, "settlement/report.html", context)


def _apply(request, tenancy_id, change, **arguments):
    """Run a deduction change, explain a refusal, and return to the comparison."""
    try:
        change(user=request.user, **arguments)
    except services.DeductionRefused as error:
        messages.error(request, str(error))
    return redirect("tenancy-comparison", tenancy_id)


def _get_deduction(request, deduction_id):
    deductions = Deduction.objects.for_user(request.user).select_related("item__inspection")
    deduction = get_object_or_404(deductions, pk=deduction_id)
    return deduction, deduction.item.inspection.tenancy_id


@require_POST
def deduction_create(request, item_id):
    items = Item.objects.for_user(request.user).select_related("inspection")
    item = get_object_or_404(items, pk=item_id)
    tenancy_id = item.inspection.tenancy_id
    form = ProposalForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter an amount above zero and a reason.")
        return redirect("tenancy-comparison", tenancy_id)
    return _apply(request, tenancy_id, services.propose_deduction, item=item, **form.cleaned_data)


@require_POST
def deduction_accept(request, deduction_id):
    deduction, tenancy_id = _get_deduction(request, deduction_id)
    return _apply(request, tenancy_id, services.accept_deduction, deduction=deduction)


@require_POST
def deduction_dispute(request, deduction_id):
    deduction, tenancy_id = _get_deduction(request, deduction_id)
    form = ResponseForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Say why you disagree, in 1,000 characters or fewer.")
        return redirect("tenancy-comparison", tenancy_id)
    return _apply(
        request,
        tenancy_id,
        services.dispute_deduction,
        deduction=deduction,
        **form.cleaned_data,
    )


@require_POST
def deduction_withdraw(request, deduction_id):
    deduction, tenancy_id = _get_deduction(request, deduction_id)
    return _apply(request, tenancy_id, services.withdraw_deduction, deduction=deduction)
