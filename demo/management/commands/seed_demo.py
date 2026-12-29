from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from demo.services import build_draft_tenancy, build_finished_tenancy

PASSWORD = "threshold-demo"  # noqa: S105 - published in the README, development only.
PEOPLE = {
    "tenant": ("tenant@example.com", "Asha Rao"),
    "landlord": ("landlord@example.com", "Vikram Shah"),
    "outsider": ("outsider@example.com", "Neel Das"),
}


class Command(BaseCommand):
    help = "Create three demo users, a draft tenancy and a finished one. Development only."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Refusing to create accounts with a public password outside DEBUG.")
        if User.objects.filter(email=PEOPLE["tenant"][0]).exists():
            self.stdout.write("Demo data already exists.")
            return

        users = {
            key: User.objects.create_user(email, PASSWORD, name=name)
            for key, (email, name) in PEOPLE.items()
        }
        sides = {"tenant": users["tenant"], "landlord": users["landlord"]}
        build_finished_tenancy(**sides)
        build_draft_tenancy(**sides)

        self.stdout.write(self.style.SUCCESS("Demo data created."))
        for email, _ in PEOPLE.values():
            self.stdout.write(f"  {email} / {PASSWORD}")
