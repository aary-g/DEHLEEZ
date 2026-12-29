"""Views answer HTMX requests with a page fragment and plain requests with a redirect."""

from functools import wraps
from itertools import groupby

from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from tenancies.models import Tenancy

from . import services
from .forms import CorrectionForm, DisputeForm, ItemForm, ItemUpdateForm
from .images import InvalidPhoto
from .models import Dispute, Inspection, Item, Photo
from .record import record_hash

SUGGESTED_ROOMS = ["Living room", "Kitchen", "Bedroom", "Bathroom", "Balcony", "Entrance"]


def explain_conflicts(view):
    """Turn a refused action into a 409 for HTMX, or a message on the current page."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except services.Conflict as conflict:
            if _is_htmx(request):
                return HttpResponse(str(conflict), status=409, content_type="text/plain")
            messages.error(request, str(conflict))
            return redirect("inspection-detail", conflict.inspection_id)

    return wrapper


def _is_htmx(request):
    return request.headers.get("HX-Request") == "true"


def _get_for(user, model, pk):
    """Load a record only if the user belongs to its tenancy; otherwise answer 404."""
    return get_object_or_404(model.objects.for_user(user), pk=pk)


def _checklist_context(inspection, user, form=None):
    """Group items by room, with rooms in the order they were first added."""
    items = list(
        inspection.items.prefetch_related(
            "photos", "disputes__raised_by", "corrections__author", "baseline__photos"
        )
    )
    order = {}
    for item in items:
        order.setdefault(item.room, len(order))
    items.sort(key=lambda item: order[item.room])

    signatures = {signature.user_id: signature for signature in inspection.signatures.all()}
    members = list(inspection.tenancy.members.select_related("user").order_by("role"))
    return {
        "inspection": inspection,
        "rooms": [(room, list(group)) for room, group in groupby(items, lambda i: i.room)],
        "conditions": Item.Condition.choices,
        "suggested_rooms": SUGGESTED_ROOMS,
        "form": form or ItemForm(),
        "signers": [(member, signatures.get(member.user_id)) for member in members],
        "both_joined": len(members) == 2,
        "has_signed": user.pk in signatures,
        "dispute_count": sum(item.open_dispute is not None for item in items),
        "record_hash": None if inspection.is_editable else record_hash(inspection),
    }


def _checklist_response(request, inspection, form=None, status=200):
    if not _is_htmx(request) and status == 200:
        return redirect("inspection-detail", inspection.pk)
    template = "checklist" if _is_htmx(request) else "detail"
    return render(
        request,
        f"inspections/{template}.html",
        _checklist_context(inspection, request.user, form),
        status=status,
    )


def _photos_response(request, item, error=None):
    if not _is_htmx(request) and error is None:
        return redirect("inspection-detail", item.inspection_id)
    context = {"item": item, "inspection": item.inspection, "error": error}
    return render(request, "inspections/photos.html", context, status=422 if error else 200)


@require_GET
def inspection_detail(request, inspection_id):
    inspection = _get_for(request.user, Inspection, inspection_id)
    context = _checklist_context(inspection, request.user)
    return render(request, "inspections/detail.html", context)


@require_POST
@explain_conflicts
def move_out_start(request, tenancy_id):
    tenancy = _get_for(request.user, Tenancy, tenancy_id)
    move_out = services.start_move_out(tenancy=tenancy, user=request.user)
    return redirect("inspection-detail", move_out.pk)


# Contents


@require_POST
@explain_conflicts
def item_create(request, inspection_id):
    inspection = _get_for(request.user, Inspection, inspection_id)
    form = ItemForm(request.POST)
    if form.is_valid():
        try:
            services.add_item(inspection=inspection, user=request.user, **form.cleaned_data)
            return _checklist_response(request, inspection)
        except services.DuplicateItem as error:
            form.add_error("name", str(error))
    return _checklist_response(request, inspection, form, status=422)


@require_POST
@explain_conflicts
def item_update(request, item_id):
    item = _get_for(request.user, Item, item_id)
    form = ItemUpdateForm(request.POST)
    if not form.is_valid():
        return HttpResponse("Not saved. Check this item.", status=422, content_type="text/plain")
    item = services.update_item(item=item, user=request.user, **form.cleaned_data)
    if _is_htmx(request):
        return render(request, "inspections/saved.html", {"item": item})
    return redirect("inspection-detail", item.inspection_id)


@require_POST
@explain_conflicts
def item_delete(request, item_id):
    item = _get_for(request.user, Item, item_id)
    services.delete_item(item=item, user=request.user)
    return _checklist_response(request, item.inspection)


@require_POST
@explain_conflicts
def photo_create(request, item_id):
    item = _get_for(request.user, Item, item_id)
    upload = request.FILES.get("photo")
    if upload is None:
        return _photos_response(request, item, error="Choose a photo to add.")
    try:
        services.add_photo(item=item, upload=upload, user=request.user)
    except InvalidPhoto as error:
        return _photos_response(request, item, error=str(error))
    return _photos_response(request, item)


@require_GET
def photo_file(request, photo_id):
    """Serve a photo to tenancy members only. Storage URLs are never exposed."""
    photo = _get_for(request.user, Photo, photo_id)
    try:
        stored = photo.file.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    response = FileResponse(stored, content_type="image/jpeg")
    response["Cache-Control"] = "private, no-cache"
    return response


@require_POST
@explain_conflicts
def photo_delete(request, photo_id):
    photo = _get_for(request.user, Photo, photo_id)
    services.delete_photo(photo=photo, user=request.user)
    return _photos_response(request, photo.item)


# Review and signing


@require_POST
@explain_conflicts
def inspection_submit(request, inspection_id):
    inspection = _get_for(request.user, Inspection, inspection_id)
    services.submit(inspection=inspection, user=request.user)
    messages.success(request, "Submitted. Both sides can now review and sign.")
    return redirect("inspection-detail", inspection.pk)


@require_POST
@explain_conflicts
def inspection_reopen(request, inspection_id):
    inspection = _get_for(request.user, Inspection, inspection_id)
    services.reopen(inspection=inspection, user=request.user)
    messages.success(request, "Reopened for changes. Any signatures were removed.")
    return redirect("inspection-detail", inspection.pk)


@require_POST
@explain_conflicts
def inspection_sign(request, inspection_id):
    inspection = _get_for(request.user, Inspection, inspection_id)
    services.sign(
        inspection=inspection, user=request.user, seen_hash=request.POST.get("record_hash", "")
    )
    messages.success(request, "You have signed this record.")
    return redirect("inspection-detail", inspection.pk)


@require_POST
@explain_conflicts
def dispute_create(request, item_id):
    item = _get_for(request.user, Item, item_id)
    form = DisputeForm(request.POST)
    if form.is_valid():
        services.raise_dispute(item=item, user=request.user, **form.cleaned_data)
        messages.success(request, f"You disputed {item}.")
    else:
        messages.error(request, "Say what is wrong, in 1,000 characters or fewer.")
    return redirect("inspection-detail", item.inspection_id)


@require_POST
@explain_conflicts
def dispute_resolve(request, dispute_id):
    dispute = _get_for(request.user, Dispute, dispute_id)
    services.resolve_dispute(dispute=dispute, user=request.user)
    messages.success(request, f"Dispute on {dispute.item} resolved.")
    return redirect("inspection-detail", dispute.item.inspection_id)


@require_POST
@explain_conflicts
def correction_create(request, item_id):
    item = _get_for(request.user, Item, item_id)
    form = CorrectionForm(request.POST)
    if form.is_valid():
        services.add_correction(item=item, user=request.user, **form.cleaned_data)
        messages.success(request, f"Correction added to {item}.")
    else:
        messages.error(request, "Write the correction, in 1,000 characters or fewer.")
    return redirect("inspection-detail", item.inspection_id)
