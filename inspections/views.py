"""Views answer HTMX requests with a page fragment and plain requests with a redirect."""

from functools import wraps
from itertools import groupby

from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from . import services
from .forms import ItemForm, ItemUpdateForm
from .images import InvalidPhoto
from .models import Inspection, Item, Photo

SUGGESTED_ROOMS = ["Living room", "Kitchen", "Bedroom", "Bathroom", "Balcony", "Entrance"]


def refuse_when_locked(view):
    """Answer 409 Conflict when the inspection stopped being a draft."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except services.InspectionLocked:
            return HttpResponse(
                "This inspection is no longer a draft. Reload the page.",
                status=409,
                content_type="text/plain",
            )

    return wrapper


def _is_htmx(request):
    return request.headers.get("HX-Request") == "true"


def _checklist_context(inspection, form=None):
    """Group items by room, with rooms in the order they were first added."""
    items = list(inspection.items.prefetch_related("photos"))
    order = {}
    for item in items:
        order.setdefault(item.room, len(order))
    items.sort(key=lambda item: order[item.room])
    return {
        "inspection": inspection,
        "rooms": [(room, list(group)) for room, group in groupby(items, lambda i: i.room)],
        "conditions": Item.Condition.choices,
        "suggested_rooms": SUGGESTED_ROOMS,
        "form": form or ItemForm(),
    }


def _checklist_response(request, inspection, form=None, status=200):
    if not _is_htmx(request) and status == 200:
        return redirect("inspection-detail", inspection.pk)
    template = "checklist" if _is_htmx(request) else "detail"
    return render(
        request,
        f"inspections/{template}.html",
        _checklist_context(inspection, form),
        status=status,
    )


def _photos_response(request, item, error=None):
    if not _is_htmx(request) and error is None:
        return redirect("inspection-detail", item.inspection_id)
    context = {"item": item, "inspection": item.inspection, "error": error}
    return render(request, "inspections/photos.html", context, status=422 if error else 200)


@require_GET
def inspection_detail(request, inspection_id):
    inspection = get_object_or_404(
        Inspection.objects.for_user(request.user).select_related("tenancy"), pk=inspection_id
    )
    return render(request, "inspections/detail.html", _checklist_context(inspection))


@require_POST
@refuse_when_locked
def item_create(request, inspection_id):
    inspection = get_object_or_404(Inspection.objects.for_user(request.user), pk=inspection_id)
    form = ItemForm(request.POST)
    if form.is_valid():
        try:
            services.add_item(inspection=inspection, **form.cleaned_data)
            return _checklist_response(request, inspection)
        except services.DuplicateItem as error:
            form.add_error("name", str(error))
    return _checklist_response(request, inspection, form, status=422)


@require_POST
@refuse_when_locked
def item_update(request, item_id):
    item = get_object_or_404(Item.objects.for_user(request.user), pk=item_id)
    form = ItemUpdateForm(request.POST)
    if not form.is_valid():
        return HttpResponse("Not saved. Check this item.", status=422, content_type="text/plain")
    services.update_item(item=item, **form.cleaned_data)
    if _is_htmx(request):
        return HttpResponse("Saved", content_type="text/plain")
    return redirect("inspection-detail", item.inspection_id)


@require_POST
@refuse_when_locked
def item_delete(request, item_id):
    item = get_object_or_404(Item.objects.for_user(request.user), pk=item_id)
    services.delete_item(item=item)
    return _checklist_response(request, item.inspection)


@require_POST
@refuse_when_locked
def photo_create(request, item_id):
    item = get_object_or_404(Item.objects.for_user(request.user), pk=item_id)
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
    photo = get_object_or_404(Photo.objects.for_user(request.user), pk=photo_id)
    response = FileResponse(photo.file.open("rb"), content_type="image/jpeg")
    response["Cache-Control"] = "private, no-cache"
    return response


@require_POST
@refuse_when_locked
def photo_delete(request, photo_id):
    photo = get_object_or_404(Photo.objects.for_user(request.user), pk=photo_id)
    services.delete_photo(photo=photo)
    return _photos_response(request, photo.item)
