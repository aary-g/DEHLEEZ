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

    # Signed is final: it has no way out.
    TRANSITIONS = {
        Status.DRAFT: {Status.SUBMITTED},
        Status.SUBMITTED: {Status.DRAFT, Status.SIGNED},
        Status.SIGNED: set(),
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenancy = models.ForeignKey(
        "tenancies.Tenancy", on_delete=models.CASCADE, related_name="inspections"
    )
    kind = models.CharField(max_length=10, choices=Kind)
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT)
    # Goes up with every change to the contents, and is part of the signed hash.
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = InspectionQuerySet.as_manager()

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["tenancy", "kind"], name="one_inspection_per_kind"),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} inspection of {self.tenancy}"

    @property
    def is_editable(self):
        return self.status == self.Status.DRAFT

    @property
    def is_submitted(self):
        return self.status == self.Status.SUBMITTED

    @property
    def is_signed(self):
        return self.status == self.Status.SIGNED

    def can_become(self, status):
        return status in self.TRANSITIONS[self.status]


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
    # For a move-out item: the signed move-in item it is compared with.
    baseline = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    room = models.CharField(max_length=60)
    name = models.CharField("item", max_length=80)
    condition = models.CharField(max_length=10, choices=Condition)
    note = models.TextField(max_length=1000, blank=True)
    # Lets an edit made from an out-of-date page be refused instead of overwriting.
    version = models.PositiveIntegerField(default=1)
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

    @property
    def open_dispute(self):
        """The unresolved dispute, if any. Reads all rows so that prefetching works."""
        return next((d for d in self.disputes.all() if d.resolved_at is None), None)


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


class Dispute(models.Model):
    """One side's objection to an item. It blocks signing until that side resolves it."""

    class QuerySet(models.QuerySet):
        def for_user(self, user):
            return self.filter(item__inspection__tenancy__members__user=user)

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="disputes")
    raised_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    reason = models.TextField(max_length=1000)
    raised_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    objects = QuerySet.as_manager()

    class Meta:
        ordering = ["raised_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["item"],
                condition=models.Q(resolved_at=None),
                name="one_open_dispute_per_item",
            ),
        ]

    def __str__(self):
        return f"Dispute on {self.item}"


class Signature(models.Model):
    """One side's agreement to the record with exactly this hash."""

    inspection = models.ForeignKey(Inspection, on_delete=models.CASCADE, related_name="signatures")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    record_hash = models.CharField(max_length=64)
    signed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["signed_at"]
        constraints = [
            models.UniqueConstraint(fields=["inspection", "user"], name="one_signature_per_user"),
        ]

    def __str__(self):
        return f"{self.user} on {self.inspection}"


class Correction(models.Model):
    """A later remark on a signed item. The signed item itself never changes."""

    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="corrections")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    text = models.TextField("correction", max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Correction to {self.item}"
