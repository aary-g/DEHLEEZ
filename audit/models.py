from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    """One link in a tenancy's hash chain. A database trigger refuses updates and deletes."""

    class Action(models.TextChoices):
        TENANCY_CREATED = "tenancy_created", "created the tenancy"
        INVITATION_CREATED = "invitation_created", "created an invitation link"
        MEMBER_JOINED = "member_joined", "joined the tenancy"
        ITEM_ADDED = "item_added", "added"
        ITEM_UPDATED = "item_updated", "changed"
        ITEM_DELETED = "item_deleted", "deleted"
        PHOTO_ADDED = "photo_added", "added a photo of"
        PHOTO_DELETED = "photo_deleted", "removed a photo of"
        SUBMITTED = "submitted", "submitted for review:"
        REOPENED = "reopened", "reopened for changes:"
        DISPUTE_RAISED = "dispute_raised", "disputed"
        DISPUTE_RESOLVED = "dispute_resolved", "resolved the dispute on"
        SIGNED = "signed", "signed"
        MOVE_OUT_STARTED = "move_out_started", "started the"
        DEDUCTION_PROPOSED = "deduction_proposed", "proposed a deduction for"
        DEDUCTION_ACCEPTED = "deduction_accepted", "accepted the deduction for"
        DEDUCTION_DISPUTED = "deduction_disputed", "disputed the deduction for"
        DEDUCTION_WITHDRAWN = "deduction_withdrawn", "withdrew the deduction for"
        CORRECTION_ADDED = "correction_added", "added a correction to"

    tenancy = models.ForeignKey(
        "tenancies.Tenancy", on_delete=models.PROTECT, related_name="audit_events"
    )
    sequence = models.PositiveIntegerField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=30, choices=Action)
    payload = models.JSONField()
    created_at = models.DateTimeField()
    previous_hash = models.CharField(max_length=64)
    hash = models.CharField(max_length=64)

    class Meta:
        ordering = ["sequence"]
        constraints = [
            models.UniqueConstraint(fields=["tenancy", "sequence"], name="one_event_per_position"),
        ]

    def __str__(self):
        return f"#{self.sequence} {self.action}"
