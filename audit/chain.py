"""The hash chain: each event's hash covers its contents and the previous event's hash."""

import hashlib
import json
from datetime import UTC

from django.db import transaction
from django.utils import timezone

from tenancies.models import Tenancy

from .models import AuditEvent

GENESIS_HASH = "0" * 64


def digest(data):
    """SHA-256 of a canonical JSON form, so equal data always gives an equal hash."""
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def timestamp(value):
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def event_hash(event):
    return digest(
        {
            "tenancy": str(event.tenancy_id),
            "sequence": event.sequence,
            "actor": event.actor_id,
            "action": event.action,
            "payload": event.payload,
            "created_at": timestamp(event.created_at),
            "previous_hash": event.previous_hash,
        }
    )


def record(*, tenancy_id, actor, action, **payload):
    """Append an event. Call it in the same transaction as the change it describes.

    Locking the tenancy row makes simultaneous events take their positions one by one.
    """
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("An audit event must share a transaction with its change.")
    Tenancy.objects.select_for_update().get(pk=tenancy_id)
    last = AuditEvent.objects.filter(tenancy_id=tenancy_id).last()
    event = AuditEvent(
        tenancy_id=tenancy_id,
        sequence=last.sequence + 1 if last else 1,
        actor=actor,
        action=action,
        payload=payload,
        created_at=timezone.now(),
        previous_hash=last.hash if last else GENESIS_HASH,
    )
    event.hash = event_hash(event)
    event.save(force_insert=True)
    return event


def chain_problems(events):
    """Describe every event that is out of place, unlinked or altered."""
    problems = []
    previous_hash = GENESIS_HASH
    for position, event in enumerate(events, start=1):
        if event.sequence != position:
            problems.append(f"Expected entry {position} but found entry {event.sequence}.")
            break
        if event.previous_hash != previous_hash:
            problems.append(f"Entry {position} does not follow from the one before it.")
        if event.hash != event_hash(event):
            problems.append(f"Entry {position} was altered.")
        previous_hash = event.hash
    return problems
