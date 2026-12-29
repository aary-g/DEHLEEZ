"""Read-only views of a tenancy: move-in against move-out, and where the deposit stands."""

from dataclasses import dataclass

from inspections.models import Inspection, Item

from .models import Deduction


@dataclass
class Row:
    """One thing in the home, as recorded at move-in, at move-out, or both."""

    before: Item | None
    after: Item | None
    deduction: Deduction | None = None

    @property
    def item(self):
        return self.after or self.before

    @property
    def condition_changed(self):
        return bool(self.before and self.after and self.before.condition != self.after.condition)


@dataclass
class Totals:
    deposit: int
    accepted: int
    unsettled: int

    @property
    def refund(self):
        """What the tenant gets back whichever way the unsettled deductions go."""
        return self.deposit - self.accepted - self.unsettled


def compare(tenancy):
    """Pair each move-out item with the move-in item it was copied from, grouped by room."""
    before = list(_items(tenancy, Inspection.Kind.MOVE_IN))
    after = list(_items(tenancy, Inspection.Kind.MOVE_OUT))
    deductions = {
        deduction.item_id: deduction
        for deduction in Deduction.objects.for_tenancy(tenancy).active()
    }
    after_by_baseline = {item.baseline_id: item for item in after if item.baseline_id}

    rows = [Row(item, after_by_baseline.get(item.pk)) for item in before]
    rows += [Row(None, item) for item in after if item.baseline_id is None]
    rooms = {}
    for row in rows:
        row.deduction = deductions.get(row.item.pk)
        rooms.setdefault(row.item.room.lower(), []).append(row)
    return [(rows[0].item.room, rows) for rows in rooms.values()]


def _items(tenancy, kind):
    return Item.objects.filter(inspection__tenancy=tenancy, inspection__kind=kind).prefetch_related(
        "photos", "corrections__author"
    )


def deposit_totals(tenancy):
    accepted = unsettled = 0
    for deduction in Deduction.objects.for_tenancy(tenancy).active():
        if deduction.status == Deduction.Status.ACCEPTED:
            accepted += deduction.amount_paise
        else:
            unsettled += deduction.amount_paise
    return Totals(tenancy.deposit_paise, accepted, unsettled)
