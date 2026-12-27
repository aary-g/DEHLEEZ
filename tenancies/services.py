"""Every change to who belongs to a tenancy goes through these functions."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from audit.chain import record
from audit.models import AuditEvent
from inspections.models import Inspection

from .models import Invitation, Member, Role, Tenancy


class InvitationError(Exception):
    """The invitation cannot be created or accepted. The message is safe to show."""


def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


@transaction.atomic
def create_tenancy(*, user, property_label, deposit_paise, role):
    """Create a tenancy with its creator as first member and an empty move-in inspection."""
    tenancy = Tenancy.objects.create(property_label=property_label, deposit_paise=deposit_paise)
    Member.objects.create(tenancy=tenancy, user=user, role=role)
    Inspection.objects.create(tenancy=tenancy, kind=Inspection.Kind.MOVE_IN)
    record(
        tenancy_id=tenancy.pk,
        actor=user,
        action=AuditEvent.Action.TENANCY_CREATED,
        property=property_label,
        deposit_paise=deposit_paise,
        role=role,
    )
    return tenancy


@transaction.atomic
def create_invitation(*, tenancy, invited_by):
    """Offer the vacant role and return the raw token, which is never stored.

    Any earlier unused link for the tenancy stops working.
    """
    tenancy = Tenancy.objects.select_for_update().get(pk=tenancy.pk)
    vacant_role = Role(tenancy.members.get(user=invited_by).role).other
    if tenancy.members.filter(role=vacant_role).exists():
        raise InvitationError("Both sides have already joined this tenancy.")

    now = timezone.now()
    tenancy.invitations.filter(accepted_at=None, revoked_at=None).update(revoked_at=now)
    token = secrets.token_urlsafe(32)
    Invitation.objects.create(
        tenancy=tenancy,
        role=vacant_role,
        token_hash=_hash_token(token),
        created_by=invited_by,
        expires_at=now + timedelta(hours=settings.INVITATION_LIFETIME_HOURS),
    )
    record(
        tenancy_id=tenancy.pk,
        actor=invited_by,
        action=AuditEvent.Action.INVITATION_CREATED,
        role=vacant_role,
    )
    return token


def get_usable_invitation(token):
    """Return the invitation for a token, or None if unknown, used, replaced or expired."""
    invitation = (
        Invitation.objects.select_related("tenancy", "created_by")
        .filter(token_hash=_hash_token(token))
        .first()
    )
    return invitation if invitation and invitation.is_usable else None


@transaction.atomic
def accept_invitation(*, token, user):
    """Join a tenancy. The tenancy row lock makes simultaneous attempts run one by one."""
    invitation = get_usable_invitation(token)
    if invitation is None:
        raise InvitationError("This invitation is no longer valid.")

    tenancy = Tenancy.objects.select_for_update().get(pk=invitation.tenancy_id)
    invitation.refresh_from_db()
    if not invitation.is_usable:
        raise InvitationError("This invitation is no longer valid.")
    if tenancy.members.filter(user=user).exists():
        raise InvitationError("You are already a member of this tenancy.")

    Member.objects.create(tenancy=tenancy, user=user, role=invitation.role)
    invitation.accepted_at = timezone.now()
    invitation.save(update_fields=["accepted_at"])
    record(
        tenancy_id=tenancy.pk,
        actor=user,
        action=AuditEvent.Action.MEMBER_JOINED,
        role=invitation.role,
    )
    return tenancy
