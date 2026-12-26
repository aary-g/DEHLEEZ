import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class InspectionQuerySet(models.QuerySet):
    def for_user(self, user):
        return self.filter(tenancy__members__user=user)


class Inspection(models.Model):
    class Kind(models.TextChoices):
        MOVE_IN = "move_in", "Move-in"
        MOVE_OUT = "move_out", "Move-out"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        SIGNED = "signed", "Signed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenancy = models.ForeignKey(
        "tenancies.Tenancy", on_delete=models.CASCADE, related_name="inspections"
    )
    kind = models.CharField(max_length=10, choices=Kind)
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = InspectionQuerySet.as_manager()

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} inspection of {self.tenancy}"

    @property
    def is_editable(self):
        return self.status == self.Status.DRAFT


class ItemQuerySet(models.QuerySet):
    def for_user(self, user):
        return self.filter(inspection__tenancy__members__user=user)


class Item(models.Model):
    class Condition(models.TextChoices):
        GOOD = "good", "Good"
        WORN = "worn", "Worn"
        DAMAGED = "damaged", "Damaged"
        MISSING = "missing", "Missing"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inspection = models.ForeignKey(Inspection, on_delete=models.CASCADE, related_name="items")
    room = models.CharField(max_length=60)
    name = models.CharField("item", max_length=80)
    condition = models.CharField(max_length=10, choices=Condition)
    note = models.TextField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ItemQuerySet.as_manager()

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                "inspection", Lower("room"), Lower("name"), name="unique_item_per_room"
            ),
        ]

    def __str__(self):
        return f"{self.room}: {self.name}"


def photo_storage_key(photo, filename):
    """Use a random key. The uploader's filename is never trusted or kept."""
    return f"photos/{uuid.uuid4()}.jpg"


class PhotoQuerySet(models.QuerySet):
    def for_user(self, user):
        return self.filter(item__inspection__tenancy__members__user=user)


class Photo(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="photos")
    file = models.FileField(upload_to=photo_storage_key)
    sha256 = models.CharField(max_length=64)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    objects = PhotoQuerySet.as_manager()

    class Meta:
        ordering = ["uploaded_at"]

    def __str__(self):
        return f"Photo of {self.item}"
