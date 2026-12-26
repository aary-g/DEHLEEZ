import pytest
from django.urls import reverse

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
