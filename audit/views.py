from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET, require_POST

from inspections.verification import verify_tenancy
from tenancies.models import Tenancy


def _history_response(request, tenancy, **context):
    events = list(tenancy.audit_events.select_related("actor").order_by("-sequence"))
    context |= {"tenancy": tenancy, "events": events, "latest": events[0] if events else None}
    return render(request, "audit/history.html", context)


@require_GET
def history(request, tenancy_id):
    tenancy = get_object_or_404(Tenancy.objects.for_user(request.user), pk=tenancy_id)
    return _history_response(request, tenancy)


@require_POST
def verify(request, tenancy_id):
    tenancy = get_object_or_404(Tenancy.objects.for_user(request.user), pk=tenancy_id)
    saved_hash = request.POST.get("saved_hash", "").strip().lower()
    checks = verify_tenancy(tenancy, saved_hash=saved_hash)
    return _history_response(
        request,
        tenancy,
        checks=checks,
        passed=all(check.passed for check in checks),
        saved_hash=saved_hash,
    )
