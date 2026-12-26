from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from tenancies.models import Invitation, Role, Tenancy
from tenancies.services import InvitationError, accept_invitation, create_invitation
from tenancies.templatetags.money import rupees


def test_creating_a_tenancy_stores_paise_and_a_move_in_draft(client_for, tenant):
    response = client_for(tenant).post(
        reverse("tenancy-create"),
        {"property_label": "Flat 4B", "deposit": "50000.55", "role": "landlord"},
    )
    tenancy = Tenancy.objects.get()
    assert response.url == reverse("tenancy-detail", args=[tenancy.pk])
    assert tenancy.deposit_paise == 5_000_055
    assert tenancy.members.get().role == Role.LANDLORD
    assert tenancy.inspections.get().kind == "move_in"


@pytest.mark.parametrize("deposit", ["-1", "10.555", "NaN", "lots"])
def test_invalid_deposit_is_refused(client_for, tenant, deposit):
    response = client_for(tenant).post(
        reverse("tenancy-create"), {"property_label": "X", "deposit": deposit, "role": "tenant"}
    )
    assert "deposit" in response.context["form"].errors
    assert not Tenancy.objects.exists()


@pytest.mark.parametrize(
    ("paise", "text"),
    [
        (0, "₹0"),
        (99_900, "₹999"),
        (1_50_000_50, "₹1,50,000.50"),
        (12_34_56_789_00, "₹12,34,56,789"),
    ],
)
def test_rupees_uses_indian_grouping(paise, text):
    assert rupees(paise) == text


def test_invited_user_joins_through_the_link(client_for, solo_tenancy, tenant, landlord):
    response = client_for(tenant).post(reverse("invitation-create", args=[solo_tenancy.pk]))
    path = response.context["invite_url"].removeprefix("http://testserver")

    client = client_for(landlord)
    assert client.get(path).status_code == 200
    assert solo_tenancy.members.count() == 1, "opening the link must not use it up"

    assert client.post(path).url == reverse("tenancy-detail", args=[solo_tenancy.pk])
    assert solo_tenancy.members.get(user=landlord).role == Role.LANDLORD


def test_raw_token_is_not_stored(solo_tenancy, tenant):
    token = create_invitation(tenancy=solo_tenancy, invited_by=tenant)
    assert token not in str(Invitation.objects.values().get())


def test_link_works_only_once(client_for, solo_tenancy, tenant, landlord, outsider):
    token = create_invitation(tenancy=solo_tenancy, invited_by=tenant)
    accept_invitation(token=token, user=landlord)
    url = reverse("invitation-accept", args=[token])
    assert client_for(outsider).get(url).status_code == 410
    assert client_for(outsider).post(url).status_code == 410
    assert not solo_tenancy.members.filter(user=outsider).exists()


def test_expired_link_is_refused(solo_tenancy, tenant, landlord):
    token = create_invitation(tenancy=solo_tenancy, invited_by=tenant)
    Invitation.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    with pytest.raises(InvitationError):
        accept_invitation(token=token, user=landlord)


def test_new_link_replaces_the_old_one(solo_tenancy, tenant, landlord):
    old = create_invitation(tenancy=solo_tenancy, invited_by=tenant)
    new = create_invitation(tenancy=solo_tenancy, invited_by=tenant)
    with pytest.raises(InvitationError):
        accept_invitation(token=old, user=landlord)
    accept_invitation(token=new, user=landlord)


def test_member_cannot_use_up_their_own_link(client_for, solo_tenancy, tenant):
    token = create_invitation(tenancy=solo_tenancy, invited_by=tenant)
    url = reverse("invitation-accept", args=[token])
    assert client_for(tenant).get(url).status_code == 302
    assert client_for(tenant).post(url).status_code == 410
    assert Invitation.objects.get().is_usable


def test_full_tenancy_cannot_issue_a_link(client_for, tenancy, tenant):
    client_for(tenant).post(reverse("invitation-create", args=[tenancy.pk]))
    assert Invitation.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_people_cannot_use_one_link_at_the_same_moment(
    solo_tenancy, tenant, landlord, outsider
):
    token = create_invitation(tenancy=solo_tenancy, invited_by=tenant)

    def attempt(user):
        try:
            accept_invitation(token=token, user=user)
            return "joined"
        except InvitationError:
            return "refused"
        finally:
            connection.close()

    with ThreadPoolExecutor(2) as pool:
        results = sorted(pool.map(attempt, [landlord, outsider]))
    assert results == ["joined", "refused"]
    assert solo_tenancy.members.count() == 2
