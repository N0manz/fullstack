from django.core.management.base import BaseCommand
from vacancies.models import Direction
from vacancies.services.hh import DIRECTION_NAMES


class Command(BaseCommand):
    help = "Создать справочник направлений без демонстрационных пользователей и вакансий"

    def handle(self, *args, **options):
        created = 0
        for slug, name in DIRECTION_NAMES.items():
            _, is_new = Direction.objects.get_or_create(slug=slug, defaults={"name": name})
            created += is_new
        self.stdout.write(self.style.SUCCESS(f"Справочник готов. Создано направлений: {created}."))
