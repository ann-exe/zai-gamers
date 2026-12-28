import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Creates the administrator from ADMIN_USERNAME and ADMIN_PASSWORD if it does not exist."

    def handle(self, *args, **options):
        username = os.environ.get("ADMIN_USERNAME")
        password = os.environ.get("ADMIN_PASSWORD")
        if not username or not password:
            raise CommandError("Ustaw zmienne ADMIN_USERNAME i ADMIN_PASSWORD.")

        User = get_user_model()
        if User.objects.filter(username=username).exists():
            self.stdout.write(f"Konto {username} już istnieje, hasło pozostaje bez zmian.")
            return
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error
        User.objects.create_user(username=username, password=password, is_staff=True)
        self.stdout.write(f"Utworzono konto administratora {username}.")
