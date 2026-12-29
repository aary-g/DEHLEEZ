import pytest
from django.urls import reverse

from accounts import throttle
from accounts.models import User

pytestmark = pytest.mark.django_db

SIGN_UP = {
    "name": "Asha",
    "email": "Asha@Example.com",
    "password1": "a-long-passphrase",
    "password2": "a-long-passphrase",
}


def test_sign_up_signs_in_and_lowercases_email(client):
    response = client.post(reverse("signup"), SIGN_UP)
    assert response.url == reverse("home")
    assert User.objects.get().email == "asha@example.com"
    assert "_auth_user_id" in client.session


def test_email_is_unique_regardless_of_case(client):
    User.objects.create_user("asha@example.com", "x", name="First")
    response = client.post(reverse("signup"), SIGN_UP)
    assert response.status_code == 200
    assert "email" in response.context["form"].errors
    assert User.objects.count() == 1


def test_sign_in_ignores_email_case(client, tenant):
    response = client.post(
        reverse("login"), {"username": "TENANT@example.com", "password": "a-long-passphrase"}
    )
    assert response.url == reverse("home")


def test_wrong_password_is_refused(client, tenant):
    response = client.post(reverse("login"), {"username": tenant.email, "password": "wrong"})
    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


@pytest.mark.parametrize(
    ("target", "expected"), [("/invite/abc/", "/invite/abc/"), ("https://evil.example/", "/")]
)
def test_sign_up_follows_only_local_redirects(client, target, expected):
    response = client.post(reverse("signup"), {**SIGN_UP, "next": target})
    assert response.url == expected


def test_landing_page_is_public(client):
    assert client.get(reverse("home")).status_code == 200


def attempt(client, email, password="wrong", **extra):
    return client.post(reverse("login"), {"username": email, "password": password}, **extra)


def test_sign_in_pauses_after_repeated_failures(client, tenant, landlord):
    for _ in range(throttle.MAX_PER_ADDRESS):
        attempt(client, tenant.email)
    response = attempt(client, tenant.email.upper(), "a-long-passphrase")
    assert "Too many failed attempts" in response.content.decode()

    other_address = attempt(client, tenant.email, "a-long-passphrase", REMOTE_ADDR="10.0.0.9")
    assert other_address.status_code == 302, "the owner elsewhere must not be locked out"


def test_success_resets_the_count(client, tenant):
    for _ in range(throttle.MAX_PER_ADDRESS - 1):
        attempt(client, tenant.email)
    assert attempt(client, tenant.email, "a-long-passphrase").status_code == 302
    client.logout()
    attempt(client, tenant.email)
    assert attempt(client, tenant.email, "a-long-passphrase").status_code == 302


@pytest.mark.parametrize(
    ("proxies", "expected"), [(0, "10.0.0.1"), (1, "3.3.3.3"), (2, "2.2.2.2"), (5, "10.0.0.1")]
)
def test_forwarded_addresses_are_trusted_only_as_configured(rf, settings, proxies, expected):
    settings.TRUSTED_PROXY_COUNT = proxies
    request = rf.get(
        "/", REMOTE_ADDR="10.0.0.1", headers={"X-Forwarded-For": "1.1.1.1, 2.2.2.2, 3.3.3.3"}
    )
    assert throttle.client_ip(request) == expected
