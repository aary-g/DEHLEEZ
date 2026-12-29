import io
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client
from PIL import Image

from accounts.models import User
from inspections.record import record_hash
from inspections.services import add_item, add_photo, sign, start_move_out, submit, update_item
from settlement.services import propose_deduction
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
def item(inspection, tenant):
    return add_item(
        inspection=inspection, user=tenant, room="Kitchen", name="Sink", condition="good"
    )


@pytest.fixture
def submitted(inspection, item, tenant, make_image):
    """A move-in record with one item and one photo, waiting for both signatures."""
    add_photo(item=item, upload=make_image(), user=tenant)
    submit(inspection=inspection, user=tenant)
    inspection.refresh_from_db()
    return inspection


@pytest.fixture
def signed(submitted, tenant, landlord):
    for user in (tenant, landlord):
        sign(inspection=submitted, user=user, seen_hash=record_hash(submitted))
    submitted.refresh_from_db()
    return submitted


@pytest.fixture
def moved_out(signed, tenancy, tenant, landlord):
    """A signed move-out record in which the sink has become damaged."""
    move_out = start_move_out(tenancy=tenancy, user=tenant)
    update_item(
        item=move_out.items.get(), user=landlord, version=1, condition="damaged", note="Cracked"
    )
    submit(inspection=move_out, user=landlord)
    move_out.refresh_from_db()
    for user in (tenant, landlord):
        sign(inspection=move_out, user=user, seen_hash=record_hash(move_out))
    move_out.refresh_from_db()
    return move_out


@pytest.fixture
def deduction(moved_out, landlord):
    return propose_deduction(
        item=moved_out.items.get(), user=landlord, amount_paise=2_000_00, reason="New sink"
    )


@pytest.fixture
def run_together():
    """Run callables in simultaneous database transactions and return their results."""

    def run(*tasks):
        start = Barrier(len(tasks))

        def attempt(task):
            try:
                start.wait(timeout=10)
                return task()
            except Exception as error:
                return error
            finally:
                connection.close()

        with ThreadPoolExecutor(len(tasks)) as pool:
            return list(pool.map(attempt, tasks))

    return run


@pytest.fixture
def make_image():
    def make(format="JPEG", size=(40, 30), name="photo.jpg", mode="RGB", **save_options):
        output = io.BytesIO()
        Image.new(mode, size, "red").save(output, format, **save_options)
        return SimpleUploadedFile(name, output.getvalue())

    return make
