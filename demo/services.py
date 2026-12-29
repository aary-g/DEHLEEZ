"""Build fake tenancies through the same services real users go through."""

import io
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from accounts.models import User
from inspections.models import Item
from inspections.record import record_hash
from inspections.services import (
    add_item,
    add_photo,
    sign,
    start_move_out,
    submit,
    update_item,
)
from settlement.services import propose_deduction
from tenancies.models import Role
from tenancies.services import accept_invitation, create_invitation, create_tenancy

Condition = Item.Condition

MOVE_IN = [
    ("Living room", "Walls", Condition.GOOD, "Freshly painted"),
    ("Living room", "Ceiling fan", Condition.WORN, "Slight wobble at full speed"),
    ("Kitchen", "Sink", Condition.GOOD, "No marks"),
    ("Kitchen", "Cabinet doors", Condition.GOOD, ""),
    ("Bathroom", "Geyser", Condition.GOOD, "Tested, heats in five minutes"),
]
MOVE_OUT_CHANGES = {
    "Walls": (Condition.WORN, "Light scuffs behind the sofa"),
    "Sink": (Condition.DAMAGED, "Chip near the tap, about 1 cm"),
}
DEDUCTIONS = {
    "Walls": (3_000_00, "Repainting one wall"),
    "Sink": (4_500_00, "Replacing the chipped sink"),
}


class DemoUnavailable(Exception):
    """Too many demos were started recently. The message is safe to show."""


def start_demo():
    """Create a private pair of demo accounts with a finished tenancy; return the tenant."""
    hour_ago = timezone.now() - timedelta(hours=1)
    started = User.objects.filter(is_demo=True, date_joined__gte=hour_ago).count() // 2
    if started >= settings.DEMO_MAX_PER_HOUR:
        raise DemoUnavailable("The demo is busy right now. Please try again in an hour.")
    with transaction.atomic():
        key = uuid.uuid4().hex
        tenant, landlord = (
            # No password, so these accounts can be reached only through the demo button.
            User.objects.create_user(f"{role}-{key}@demo.invalid", name=name, is_demo=True)
            for role, name in (("tenant", "Asha Rao"), ("landlord", "Vikram Shah"))
        )
        build_finished_tenancy(tenant=tenant, landlord=landlord)
    return tenant


def other_side(user):
    """The demo account across the table from this one, or None."""
    membership = user.memberships.order_by("joined_at").first()
    if not user.is_demo or membership is None:
        return None
    return (
        User.objects.filter(is_demo=True, memberships__tenancy=membership.tenancy_id)
        .exclude(pk=user.pk)
        .first()
    )


def build_draft_tenancy(*, tenant, landlord, label="Flat 4B, Lake View"):
    """A shared tenancy whose move-in inspection is filled in but not submitted."""
    tenancy = create_tenancy(
        user=tenant, property_label=label, deposit_paise=1_50_000_00, role=Role.TENANT
    )
    accept_invitation(token=create_invitation(tenancy=tenancy, invited_by=tenant), user=landlord)
    move_in = tenancy.inspections.get()
    for room, name, condition, note in MOVE_IN:
        item = add_item(
            inspection=move_in, user=tenant, room=room, name=name, condition=condition, note=note
        )
        if name == "Sink":
            add_photo(item=item, upload=draw_sink(chipped=False), user=tenant)
    return tenancy


def build_finished_tenancy(*, tenant, landlord):
    """A tenancy signed at both ends, with deductions waiting for the tenant's answer."""
    tenancy = build_draft_tenancy(tenant=tenant, landlord=landlord, label="Flat 12A, Park Street")
    _submit_and_sign(tenancy.inspections.get(), tenant, landlord)

    move_out = start_move_out(tenancy=tenancy, user=landlord)
    for item in move_out.items.all():
        if item.name in MOVE_OUT_CHANGES:
            condition, note = MOVE_OUT_CHANGES[item.name]
            update_item(
                item=item, user=landlord, version=item.version, condition=condition, note=note
            )
        if item.name == "Sink":
            add_photo(item=item, upload=draw_sink(chipped=True), user=landlord)
    _submit_and_sign(move_out, landlord, tenant)

    for item in move_out.items.filter(name__in=DEDUCTIONS):
        amount, reason = DEDUCTIONS[item.name]
        propose_deduction(item=item, user=landlord, amount_paise=amount, reason=reason)
    return tenancy


def _submit_and_sign(inspection, *users):
    submit(inspection=inspection, user=users[0])
    inspection.refresh_from_db()
    for user in users:
        sign(inspection=inspection, user=user, seen_hash=record_hash(inspection))


def draw_sink(*, chipped):
    """Draw a sink, so the demo needs no real photographs."""
    image = Image.new("RGB", (800, 600), "#b9c8c4")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((100, 165, 700, 535), 40, fill="#eef2f1", outline="#7f908c", width=7)
    draw.rounded_rectangle((155, 220, 645, 480), 34, fill="#d5dedb")
    draw.rectangle((383, 80, 417, 255), fill="#7f908c")
    if chipped:
        draw.polygon([(460, 173), (496, 173), (482, 200), (467, 195)], fill="#5b3a2e")
    output = io.BytesIO()
    image.save(output, "JPEG")
    return SimpleUploadedFile("sink.jpg", output.getvalue())
