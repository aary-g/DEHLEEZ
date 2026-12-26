import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image

from accounts.models import User
from inspections.services import add_item
from tenancies.models import Role
from tenancies.services import accept_invitation, create_invitation, create_tenancy


@pytest.fixture(autouse=True)
def test_settings(settings, tmp_path):
    """Keep test uploads out of the project and hash passwords quickly."""
    settings.MEDIA_ROOT = tmp_path
    settings.SECURE_SSL_REDIRECT = False
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def make_user(db):
    def make(name):
        return User.objects.create_user(f"{name}@example.com", "a-long-passphrase", name=name)

    return make


@pytest.fixture
def tenant(make_user):
    return make_user("tenant")


@pytest.fixture
def landlord(make_user):
    return make_user("landlord")


@pytest.fixture
def outsider(make_user):
    return make_user("outsider")


@pytest.fixture
def client_for():
    def make(user):
        client = Client()
        client.force_login(user)
        return client

    return make


@pytest.fixture
def solo_tenancy(tenant):
    """A tenancy whose landlord has not joined yet."""
    return create_tenancy(
        user=tenant, property_label="Flat 4B", deposit_paise=50_000_00, role=Role.TENANT
    )


@pytest.fixture
def tenancy(solo_tenancy, tenant, landlord):
    token = create_invitation(tenancy=solo_tenancy, invited_by=tenant)
    return accept_invitation(token=token, user=landlord)


@pytest.fixture
def inspection(tenancy):
    return tenancy.inspections.get()


@pytest.fixture
def item(inspection):
    return add_item(inspection=inspection, room="Kitchen", name="Sink", condition="good")


@pytest.fixture
def make_image():
    def make(format="JPEG", size=(40, 30), name="photo.jpg", mode="RGB", **save_options):
        output = io.BytesIO()
        Image.new(mode, size, "red").save(output, format, **save_options)
        return SimpleUploadedFile(name, output.getvalue())

    return make
