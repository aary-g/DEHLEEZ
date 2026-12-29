import pytest
from django.contrib.auth import get_user
from django.urls import reverse

from accounts.models import User
from inspections.verification import verify_tenancy
from tenancies.models import Tenancy

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def demo_enabled(settings):
    settings.DEMO_ENABLED = True


def test_visitor_reaches_the_report_without_an_account(client):
    page = client.post(reverse("demo-start"), follow=True)
    assert "Repainting one wall" in page.content.decode()
    tenancy = Tenancy.objects.get()
    report = client.get(reverse("tenancy-report", args=[tenancy.pk]))
    assert "₹1,42,500" in report.content.decode()
    assert all(check.passed for check in verify_tenancy(tenancy))


def test_each_visitor_gets_a_private_copy(client, client_for):
    client.post(reverse("demo-start"))
    first = Tenancy.objects.get()
    client.logout()
    client.post(reverse("demo-start"))
    assert client.get(reverse("tenancy-detail", args=[first.pk])).status_code == 404


def test_visitor_can_switch_sides(client):
    client.post(reverse("demo-start"))
    tenant = get_user(client)
    page = client.post(reverse("demo-switch"), follow=True)
    assert get_user(client) != tenant
    assert page.context["role"] == "landlord"
    client.post(reverse("demo-switch"))
    assert get_user(client) == tenant


def test_real_users_can_never_switch(client_for, tenancy, tenant, landlord):
    """Even across from a demo account, and in either direction."""
    client = client_for(tenant)
    assert client.post(reverse("demo-switch")).status_code == 404
    User.objects.filter(pk=landlord.pk).update(is_demo=True)
    assert client.post(reverse("demo-switch")).status_code == 404
    landlord.refresh_from_db()
    assert client_for(landlord).post(reverse("demo-switch")).status_code == 404


def test_demo_accounts_have_no_password(client):
    client.post(reverse("demo-start"))
    assert not any(user.has_usable_password() for user in User.objects.all())


def test_demo_can_be_turned_off_and_is_limited(client, settings):
    settings.DEMO_MAX_PER_HOUR = 0
    assert "busy" in client.post(reverse("demo-start"), follow=True).content.decode()
    settings.DEMO_ENABLED = False
    assert client.post(reverse("demo-start")).status_code == 404
    assert "Try the demo" not in client.get(reverse("home")).content.decode()
    assert not User.objects.exists()
