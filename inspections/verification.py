"""Compare what is stored now with what the audit log says happened."""

import hashlib
from dataclasses import dataclass, field

from django.db import transaction

from audit.chain import chain_problems
from audit.models import AuditEvent
from settlement.verification import deduction_problems
from tenancies.models import Tenancy

from .models import Correction, Inspection, Photo
from .record import record_hash

Action = AuditEvent.Action


@dataclass
class Check:
    name: str
    problems: list[str]

    @property
    def passed(self):
        return not self.problems


@dataclass
class LoggedInspection:
    """An inspection's state as rebuilt from the audit log alone."""

    status: str = Inspection.Status.DRAFT
    record_hash: str = ""
    signatures: dict = field(default_factory=dict)
    corrections: dict = field(default_factory=dict)


@transaction.atomic
def verify_tenancy(tenancy, *, saved_hash=""):
    """Run every check. Writers wait on these locks, so the picture is consistent."""
    # Same order as every writer: inspections first, then the tenancy.
    inspections = list(
        Inspection.objects.select_for_update().filter(tenancy=tenancy).order_by("pk")
    )
    Tenancy.objects.select_for_update().get(pk=tenancy.pk)
    events = list(tenancy.audit_events.all())
    logged = _replay(events)
    logged_deductions = {
        event.payload["deduction"]: event.payload
        for event in events
        if "deduction" in event.payload
    }

    checks = [
        Check("History is unbroken", chain_problems(events)),
        Check("Photos match their fingerprints", _photo_problems(tenancy)),
        Check(
            "Records and signatures match the history",
            [
                problem
                for inspection in inspections
                for problem in _inspection_problems(
                    inspection, logged.get(str(inspection.pk), LoggedInspection())
                )
            ],
        ),
        Check(
            "Deductions match the history",
            deduction_problems(tenancy, logged_deductions),
        ),
    ]
    if saved_hash:
        known = any(event.hash == saved_hash for event in events)
        problems = [] if known else ["This hash is not part of the history."]
        checks.append(Check("Your saved hash is in the history", problems))
    return checks


def _replay(events):
    inspections = {}
    for event in events:
        payload = event.payload
        if "inspection" not in payload:
            continue
        state = inspections.setdefault(payload["inspection"], LoggedInspection())
        match event.action:
            case Action.SUBMITTED:
                state.status = Inspection.Status.SUBMITTED
                state.record_hash = payload["record_hash"]
            case Action.REOPENED:
                state.status = Inspection.Status.DRAFT
                state.signatures = {}
            case Action.DISPUTE_RAISED:
                state.signatures = {}
            case Action.SIGNED:
                state.signatures[event.actor_id] = payload["record_hash"]
                if payload["complete"]:
                    state.status = Inspection.Status.SIGNED
            case Action.CORRECTION_ADDED:
                state.corrections[payload["correction"]] = payload["text"]
    return inspections


def _photo_problems(tenancy):
    problems = []
    photos = Photo.objects.filter(item__inspection__tenancy=tenancy).select_related("item")
    for photo in photos:
        try:
            with photo.file.open("rb") as stored:
                actual = hashlib.file_digest(stored, "sha256").hexdigest()
        except FileNotFoundError:
            problems.append(f"A photo of {photo.item} is missing.")
            continue
        if actual != photo.sha256:
            problems.append(f"A photo of {photo.item} was altered.")
    return problems


def _inspection_problems(inspection, logged):
    name = inspection.get_kind_display()
    problems = []
    if inspection.status != logged.status:
        problems.append(f"{name}: the status differs from the history.")
    # A draft has no agreed contents yet, so there is nothing to compare.
    if logged.status != Inspection.Status.DRAFT and record_hash(inspection) != logged.record_hash:
        problems.append(f"{name}: the contents changed after they were submitted.")
    if dict(inspection.signatures.values_list("user_id", "record_hash")) != logged.signatures:
        problems.append(f"{name}: the signatures differ from the history.")
    corrections = Correction.objects.filter(item__inspection=inspection)
    if {str(c.pk): c.text for c in corrections} != logged.corrections:
        problems.append(f"{name}: the corrections differ from the history.")
    return problems
