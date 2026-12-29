from django.conf import settings
from django.db import models


class DeductionQuerySet(models.QuerySet):
    def for_user(self, user):
        return self.filter(item__inspection__tenancy__members__user=user)

    def for_tenancy(self, tenancy):
        return self.filter(item__inspection__tenancy=tenancy)

    def active(self):
        return self.exclude(status=Deduction.Status.WITHDRAWN)


class Deduction(models.Model):
    """An amount the landlord proposes to keep for one item of the signed move-out record.

    The amount and reason never change. A different amount means withdrawing this one and
    proposing another, so the tenant always answers exactly what they saw.
    """

    class Status(models.TextChoices):
        PROPOSED = "proposed", "Waiting for the tenant"
        ACCEPTED = "accepted", "Accepted"
        DISPUTED = "disputed", "Disputed"
        WITHDRAWN = "withdrawn", "Withdrawn"

    # An accepted deduction is final. A disputed one can still be accepted or withdrawn.
    TRANSITIONS = {
        Status.PROPOSED: {Status.ACCEPTED, Status.DISPUTED, Status.WITHDRAWN},
        Status.DISPUTED: {Status.ACCEPTED, Status.WITHDRAWN},
        Status.ACCEPTED: set(),
        Status.WITHDRAWN: set(),
    }

    item = models.ForeignKey(
        "inspections.Item", on_delete=models.PROTECT, related_name="deductions"
    )
    amount_paise = models.PositiveBigIntegerField()
    reason = models.TextField(max_length=1000)
    status = models.CharField(max_length=10, choices=Status, default=Status.PROPOSED)
    response = models.TextField(max_length=1000, blank=True)
    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    proposed_at = models.DateTimeField(auto_now_add=True)

    objects = DeductionQuerySet.as_manager()

    class Meta:
        ordering = ["proposed_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["item"],
                condition=~models.Q(status="withdrawn"),
                name="one_active_deduction_per_item",
            ),
            models.CheckConstraint(
                condition=models.Q(amount_paise__gt=0), name="deduction_is_positive"
            ),
        ]

    def __str__(self):
        return f"Deduction for {self.item}"

    def can_become(self, status):
        return status in self.TRANSITIONS[self.status]
