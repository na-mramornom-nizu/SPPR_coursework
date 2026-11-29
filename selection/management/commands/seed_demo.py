import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from selection.services import run_calculation, seed_for_user


class Command(BaseCommand):
    help = "Создать учебный каталог, сценарий и первый расчёт для пользователя."

    def add_arguments(self, parser):
        parser.add_argument("--username", default=os.environ.get("DEMO_USERNAME", "student"))
        parser.add_argument("--password", default=os.environ.get("DEMO_PASSWORD"))

    def handle(self, *args, **options):
        user_model = get_user_model()
        user = user_model.objects.filter(username=options["username"]).first()
        if user is None:
            if not options["password"]:
                raise CommandError(
                    "Для нового аккаунта задайте DEMO_PASSWORD или --password. Пароль в коде не задан."
                )
            user = user_model.objects.create_user(
                username=options["username"], password=options["password"]
            )
        seeded = seed_for_user(user)
        if not seeded["scenario"].calculations.exists():
            run_calculation(seeded["scenario"], user)
        self.stdout.write(
            self.style.SUCCESS(
                f"Учебный пример для {user.username}: добавлено помещений — {seeded['premises_created']}. Пароль существующего аккаунта не изменяется."
            )
        )
