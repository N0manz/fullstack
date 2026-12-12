from datetime import timedelta
import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from vacancies.models import Direction, SyncRun, Vacancy
from vacancies.companies import reconcile_company_identities
from .hh import DIRECTION_NAMES, HhVacancyScraper

logger = logging.getLogger(__name__)


class SyncAlreadyRunning(Exception):
    pass


def sync_vacancies(*, user=None, max_pages=None, directions=None, companies=None, scraper=None, base_only=False):
    # A DB constraint protects both web requests and separate cron/CLI processes.
    SyncRun.objects.filter(status=SyncRun.Status.RUNNING,
                           started_at__lt=timezone.now() - timedelta(minutes=10)).update(
        status=SyncRun.Status.FAILED, finished_at=timezone.now(), error="Прерванный сбор: истекло время блокировки",
    )
    try:
        with transaction.atomic():
            run = SyncRun.objects.create(initiated_by=user)
    except IntegrityError as exc:
        raise SyncAlreadyRunning("Сбор уже запущен. Дождитесь его завершения.") from exc
    try:
        scraper = scraper or HhVacancyScraper(
            workers=settings.HH_WORKERS, timeout=settings.HH_TIMEOUT,
            max_seconds=settings.HH_MAX_SECONDS, max_pages=max_pages, directions=directions, companies=companies,
            base_only=base_only,
        )
        result = scraper.fetch_all()
        if not result.successful_pages or (not result.vacancies and result.errors):
            raise RuntimeError("\n".join(result.errors) or "Нет успешных ответов от hh.ru")
        created_count = 0
        with transaction.atomic():
            direction_models = {slug: Direction.objects.get_or_create(slug=slug, defaults={"name": name})[0]
                                for slug, name in DIRECTION_NAMES.items()}
            known_skills = dict(Vacancy.objects.filter(
                external_id__in=[item.external_id for item in result.vacancies],
            ).values_list("external_id", "skills"))
            known_employers = dict(Vacancy.objects.filter(
                external_id__in=[item.external_id for item in result.vacancies],
            ).values_list("external_id", "hh_employer_id"))
            for item in result.vacancies:
                vacancy, created = Vacancy.objects.update_or_create(external_id=item.external_id, defaults={
                    "title": item.title, "company": item.company, "grade": item.grade,
                    "hh_employer_id": item.hh_employer_id or known_employers.get(item.external_id, ""),
                    "city": item.city, "salary_from": item.salary_from, "salary_to": item.salary_to,
                    "salary_currency": item.salary_currency, "salary_gross": item.salary_gross,
                    "url": item.url, "published_at": item.published_at,
                    "skills": sorted(set(known_skills.get(item.external_id, [])) | item.skills),
                })
                # Limited/partial searches must not discard an already known direction.
                vacancy.directions.add(*(direction_models[slug] for slug in item.directions))
                created_count += int(created)
            reconcile_company_identities()
            run.status = SyncRun.Status.PARTIAL if result.errors else SyncRun.Status.COMPLETED
            run.fetched_count = len(result.vacancies)
            run.created_count = created_count
            run.error = "\n".join(result.errors)
            run.finished_at = timezone.now()
            run.save()
    except Exception as exc:
        logger.exception("HH sync failed")
        run.status = SyncRun.Status.FAILED
        run.error = str(exc)[:20000]
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "error", "finished_at"])
    return run
