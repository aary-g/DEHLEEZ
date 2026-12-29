from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from inspections.models import Inspection

from . import services
from .forms import TenancyForm
from .models import Role, Tenancy


@login_not_required
@require_GET
def home(request):
    if not request.user.is_authenticated:
        return render(request, "landing.html")
    memberships = request.user.memberships.select_related("tenancy").order_by("-joined_at")
    return render(request, "tenancies/list.html", {"memberships": memberships})


@require_http_methods(["GET", "POST"])
def tenancy_create(request):
    form = TenancyForm(request.POST or None)
    if form.is_valid():
        tenancy = services.create_tenancy(user=request.user, **form.cleaned_data)
        return redirect("tenancy-detail", tenancy.pk)
    return render(request, "tenancies/create.html", {"form": form})


def _detail_context(tenancy):
    members = {member.role: member for member in tenancy.members.select_related("user")}
    inspections = {inspection.kind: inspection for inspection in tenancy.inspections.all()}
    move_in = inspections[Inspection.Kind.MOVE_IN]
    move_out = inspections.get(Inspection.Kind.MOVE_OUT)
    return {
        "tenancy": tenancy,
        "move_out": move_out,
        "can_start_move_out": move_in.is_signed and move_out is None,
        "seats": [(role.label, members.get(role)) for role in Role],
        "vacant_role": next((role.label for role in Role if role not in members), None),
        "inspections": inspections.values(),
    }


@require_GET
def tenancy_detail(request, tenancy_id):
    tenancy = get_object_or_404(Tenancy.objects.for_user(request.user), pk=tenancy_id)
    return render(request, "tenancies/detail.html", _detail_context(tenancy))


@require_POST
@never_cache
def invitation_create(request, tenancy_id):
    tenancy = get_object_or_404(Tenancy.objects.for_user(request.user), pk=tenancy_id)
    try:
        token = services.create_invitation(tenancy=tenancy, invited_by=request.user)
    except services.InvitationError as error:
        messages.error(request, str(error))
        return redirect("tenancy-detail", tenancy.pk)
    # Rendered, not redirected: this is the only time the raw link exists.
    context = _detail_context(tenancy)
    context["invite_url"] = request.build_absolute_uri(reverse("invitation-accept", args=[token]))
    return render(request, "tenancies/detail.html", context)


@require_http_methods(["GET", "POST"])
@never_cache
def invitation_accept(request, token):
    """GET shows what is on offer; only an explicit POST uses up the link."""
    if request.method == "POST":
        try:
            tenancy = services.accept_invitation(token=token, user=request.user)
        except services.InvitationError as error:
            return render(request, "tenancies/invite_invalid.html", {"reason": error}, status=410)
        messages.success(request, f"You have joined {tenancy}.")
        return redirect("tenancy-detail", tenancy.pk)

    invitation = services.get_usable_invitation(token)
    if invitation is None:
        reason = "This invitation is no longer valid."
        return render(request, "tenancies/invite_invalid.html", {"reason": reason}, status=410)
    if invitation.tenancy.members.filter(user=request.user).exists():
        messages.info(request, "This link is for the other party. Send it to them to join.")
        return redirect("tenancy-detail", invitation.tenancy_id)
    return render(request, "tenancies/invite_accept.html", {"invitation": invitation})
