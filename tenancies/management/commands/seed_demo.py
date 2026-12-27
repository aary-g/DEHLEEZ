import io

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from PIL import Image, ImageDraw

from accounts.models import User
from inspections.models import Item
from inspections.services import add_item, add_photo
from tenancies.models import Role
from tenancies.services import accept_invitation, create_invitation, create_tenancy

PASSWORD = "threshold-demo"  # noqa: S105 - published in the README, development only.
PEOPLE = {
    "tenant": ("tenant@example.com", "Asha Rao"),
    "landlord": ("landlord@example.com", "Vikram Shah"),
    "outsider": ("outsider@example.com", "Neel Das"),
}
ITEMS = [
    ("Living room", "Walls", Item.Condition.GOOD, "Freshly painted"),
    ("Living room", "Ceiling fan", Item.Condition.WORN, "Slight wobble at full speed"),
    ("Kitchen", "Sink", Item.Condition.DAMAGED, "Chip near the tap"),
    ("Kitchen", "Cabinet doors", Item.Condition.GOOD, ""),
    ("Bathroom", "Geyser", Item.Condition.GOOD, "Tested, heats in five minutes"),
]


def placeholder_photo():
    """Draw a sink with a chip, so the demo needs no real photographs."""
    image = Image.new("RGB", (1200, 900), "#b9c8c4")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((150, 250, 1050, 800), 60, fill="#eef2f1", outline="#7f908c", width=10)
    draw.rounded_rectangle((230, 330, 970, 720), 50, fill="#d5dedb")
    draw.rectangle((575, 120, 625, 380), fill="#7f908c")
    draw.polygon([(690, 262), (740, 262), (722, 300), (700, 292)], fill="#5b3a2e")
    output = io.BytesIO()
    image.save(output, "JPEG")
    return SimpleUploadedFile("sink.jpg", output.getvalue())


class Command(BaseCommand):
    help = "Create three demo users and one shared tenancy. Development only."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Refusing to create accounts with a public password outside DEBUG.")
        if User.objects.filter(email=PEOPLE["tenant"][0]).exists():
            self.stdout.write("Demo data already exists.")
            return

        users = {
            key: User.objects.create_user(email, PASSWORD, name=name)
            for key, (email, name) in PEOPLE.items()
        }
        tenancy = create_tenancy(
            user=users["tenant"],
            property_label="Flat 4B, Lake View",
            deposit_paise=1_50_000_00,
            role=Role.TENANT,
        )
        token = create_invitation(tenancy=tenancy, invited_by=users["tenant"])
        accept_invitation(token=token, user=users["landlord"])

        inspection = tenancy.inspections.get()
        for room, name, condition, note in ITEMS:
            item = add_item(
                inspection=inspection,
                user=users["tenant"],
                room=room,
                name=name,
                condition=condition,
                note=note,
            )
            if name == "Sink":
                add_photo(item=item, upload=placeholder_photo(), user=users["tenant"])

        self.stdout.write(self.style.SUCCESS("Demo data created."))
        for email, _ in PEOPLE.values():
            self.stdout.write(f"  {email} / {PASSWORD}")
