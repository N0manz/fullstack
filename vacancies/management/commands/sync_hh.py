from django.core.management.base import BaseCommand, CommandError
from vacancies.models import SyncRun
from vacancies.services.hh import DIRECTION_NAMES
from vacancies.services.sync import SyncAlreadyRunning, sync_vacancies


class Command(BaseCommand):
    help = "Собрать реальные вакансии с hh.ru и сохранить их в БД"

    def add_arguments(self, parser):
        parser.add_argument("--max-pages", type=int, help="Ограничить страницы каждого подзапроса (1–5)")
        parser.add_argument("--directions", nargs="+", choices=tuple(DIRECTION_NAMES), help="По умолчанию все направления")

    def handle(self, *args, **options):
        pages = options["max_pages"]
        if pages is not None and not 1 <= pages <= 5:
            raise CommandError("--max-pages должен быть от 1 до 5")
        self.stdout.write("Сбор вакансий hh.ru…")
        try:
            run = sync_vacancies(max_pages=pages, directions=options["directions"])
        except SyncAlreadyRunning as exc:
            raise CommandError(str(exc)) from exc
        if run.status == SyncRun.Status.FAILED:
            raise CommandError(run.error)
        self.stdout.write(self.style.SUCCESS(
            f"{run.get_status_display()}: получено {run.fetched_count}, новых {run.created_count}."
        ))
        if run.error:
            self.stderr.write(self.style.WARNING(run.error))
            raise CommandError("Сбор завершён частично; полученные вакансии сохранены. См. историю сбора.")
