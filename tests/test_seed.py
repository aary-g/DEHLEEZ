import pytest
from django.core.management import CommandError, call_command

from accounts.models import User
from inspections.models import Photo


def test_seed_is_repeatable_and_creates_three_users(db, settings):
    settings.DEBUG = True
    call_command("seed_demo")
    call_command("seed_demo")
    assert User.objects.count() == 3
    assert Photo.objects.count() == 3


def test_seed_refuses_outside_debug(db, settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("seed_demo")
    assert not User.objects.exists()
