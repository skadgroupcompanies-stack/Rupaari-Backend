"""Management command to optionally create an initial superuser from environment variables."""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Ensure a superuser exists when configured via environment variables."

    def add_arguments(self, parser):
        parser.add_argument(
            "--if-configured",
            action="store_true",
            help="Skip silently if superuser environment variables are not set.",
        )

    def handle(self, *args, **options):
        phone = os.environ.get("DJANGO_SUPERUSER_PHONE", "").strip()
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "").strip()
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "admin@rupaari.com").strip()
        full_name = os.environ.get("DJANGO_SUPERUSER_NAME", "RUPAARI Owner").strip()

        if not phone or not password:
            if options["if_configured"]:
                self.stdout.write("ensure_admin: superuser env vars not set, skipping.")
                return
            self.stderr.write(
                self.style.ERROR("Set DJANGO_SUPERUSER_PHONE and DJANGO_SUPERUSER_PASSWORD.")
            )
            return

        User = get_user_model()
        user, created = User.objects.get_or_create(
            phone=phone,
            defaults={
                "email": email,
                "full_name": full_name,
                "is_staff": True,
                "is_superuser": True,
                "phone_verified": True,
            },
        )
        if created:
            user.set_password(password)
            user.save()
            self.stdout.write(self.style.SUCCESS(f"Created superuser {phone}."))
        else:
            self.stdout.write(f"Superuser {phone} already exists.")
