from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from . import services


@login_not_required
@require_POST
def demo_start(request):
    """Give the visitor their own demo tenancy and sign them in as its tenant."""
    if not settings.DEMO_ENABLED:
        raise Http404
    try:
        tenant = services.start_demo()
    except services.DemoUnavailable as error:
        messages.error(request, str(error))
        return redirect("home")
    login(request, tenant)
    return redirect("tenancy-comparison", tenant.memberships.get().tenancy_id)


@require_POST
def demo_switch(request):
    """Sign a demo visitor in as the other demo account of the same tenancy."""
    other = services.other_side(request.user)
    if other is None:
        raise Http404
    tenancy_id = other.memberships.order_by("joined_at").first().tenancy_id
    login(request, other)
    return redirect("tenancy-comparison", tenancy_id)
