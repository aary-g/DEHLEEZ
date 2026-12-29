"""Rule 1: only members of a tenancy can read or change its data and photos."""

import pytest
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from inspections.models import Dispute
from inspections.services import add_photo
from settlement.models import Deduction

PUBLIC = {"home", "signup", "login", "demo-start", "healthz"}
# Reached without membership by design: they act on the signed-in user or a secret token.
NOT_TENANCY_SCOPED = PUBLIC | {"logout", "tenancy-create", "invitation-accept", "demo-switch"}
READS = {
    "tenancy-detail",
    "tenancy-history",
    "tenancy-comparison",
    "tenancy-report",
    "inspection-detail",
    "photo-file",
}


def named_routes(patterns=None):
    for pattern in patterns or get_resolver().url_patterns:
        if isinstance(pattern, URLResolver):
            yield from named_routes(pattern.url_patterns)
        elif isinstance(pattern, URLPattern):
            yield pattern.name


SCOPED = sorted(set(named_routes()) - NOT_TENANCY_SCOPED)


@pytest.fixture
def url_for(tenancy, inspection, item, tenant, make_image):
    photo = add_photo(item=item, upload=make_image(), user=tenant)
    dispute = Dispute.objects.create(item=item, raised_by=tenant, reason="Chipped")
    ids = {"tenancy": tenancy, "invitation": tenancy, "inspection": inspection, "photo": photo}
    ids |= {"item": item, "dispute": dispute, "correction": item, "move": tenancy}
    ids |= {
        "deduction": Deduction.objects.create(
            item=item, amount_paise=1, reason="Chip", proposed_by=tenant
        )
    }
    special = {"item-create": inspection, "photo-create": item, "dispute-create": item}
    special |= {"deduction-create": item}

    def url(name):
        target = special.get(name) or ids[name.split("-")[0]]
        return reverse(name, args=[target.pk])

    return url


def request(client, name, url):
    return client.get(url) if name in READS else client.post(url)


@pytest.mark.parametrize("name", SCOPED)
def test_outsider_is_refused_everywhere(client_for, outsider, url_for, name, item):
    """New tenancy routes are picked up automatically, so none can be forgotten."""
    response = request(client_for(outsider), name, url_for(name))
    assert response.status_code == 404
    assert "Flat 4B" not in response.content.decode()
    item.refresh_from_db()
    assert item.photos.count() == 1


@pytest.mark.parametrize("name", SCOPED)
def test_signed_out_visitor_is_sent_to_sign_in(client, url_for, name):
    response = request(client, name, url_for(name))
    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


@pytest.mark.parametrize("name", sorted(READS))
def test_both_members_can_read(client_for, tenant, landlord, url_for, name):
    for user in (tenant, landlord):
        assert client_for(user).get(url_for(name)).status_code == 200


def test_list_shows_only_own_tenancies(client_for, tenancy, tenant, outsider):
    assert "Flat 4B" in client_for(tenant).get("/").content.decode()
    assert "Flat 4B" not in client_for(outsider).get("/").content.decode()
