from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from io import StringIO
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
import json
import time

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from ..models import Direction, SyncRun, Vacancy
from ..services.hh import FetchResult, HhError, HhVacancyScraper, infer_grade, infer_skills, parse_vacancy
from ..services.queries import QUERIES
from ..services.sync import SyncAlreadyRunning, sync_vacancies
from ..services.trends import period_windows, vacancy_trend


def hh_node(id=123, **overrides):
    return {
        "vacancyId": id, "name": "Senior Java разработчик", "company": {"visibleName": "Команда"},
        "area": {"name": "Москва"}, "workExperience": "between3And6",
        "compensation": {"from": 4000, "to": 6000, "currencyCode": "USD", "gross": False},
        "publicationTime": {"$": "2026-11-12T12:00:00+03:00"},
        "snippet": {"requirement": "<highlight>Spring</highlight>, Kafka, PostgreSQL, Docker"},
        "links": {"desktop": f"https://hh.ru/vacancy/{id}"}, **overrides,
    }


def make_vacancy(id, published_at, **overrides):
    return Vacancy.objects.create(external_id=str(id), title="Java разработчик", company="Команда",
                                  grade="middle", city="Москва", published_at=published_at,
                                  url=f"https://hh.ru/vacancy/{id}", **overrides)


class ScraperTests(SimpleTestCase):
    def test_all_original_queries_and_limits_are_preserved(self):
        self.assertEqual(len(QUERIES), 56)
        self.assertEqual({q[0] for q in QUERIES}, {"java", "react", "fullstack"})
        self.assertEqual([q[3] for q in QUERIES[:3]], [5, 5, 5])

    def test_real_payload_shape_and_original_currency(self):
        item = parse_vacancy(hh_node(), "java", "spring")
        self.assertEqual(item.external_id, "123")
        self.assertEqual(item.grade, "senior")
        self.assertEqual(item.salary_from, 4000)
        self.assertEqual(item.salary_currency, "USD")
        self.assertFalse(item.salary_gross)
        self.assertEqual(item.published_at.hour, 9)
        self.assertTrue({"java", "spring", "kafka", "postgresql", "docker"}.issubset(item.skills))

    def test_grade_priority_and_experience_fallback(self):
        for title, experience, expected in [
            ("Senior Team Lead", "noExperience", "lead"), ("Стажёр Java", "between3And6", "junior"),
            ("React developer", "between1And3", "middle"), ("Разработчик", "moreThan6", "lead"),
        ]:
            with self.subTest(title=title):
                self.assertEqual(infer_grade(title, experience), expected)

    def test_skills_use_token_boundaries(self):
        skills = infer_skills("Fullstack JavaScript developer", "Django, Node.js, MongoDB", "fullstack")
        self.assertIn("javascript", skills)
        self.assertIn("django", skills)
        self.assertNotIn("java", skills)
        self.assertNotIn("go", skills)

    def test_invalid_date_is_not_fabricated_and_unsafe_link_is_replaced(self):
        with self.assertRaises(ValueError):
            parse_vacancy(hh_node(publicationTime={}), "java", "java")
        item = parse_vacancy(hh_node(links={"desktop": "javascript:alert(1)"}), "java", "java")
        self.assertEqual(item.url, "https://hh.ru/vacancy/123")
        item = parse_vacancy(hh_node(publicationTime={"@timestamp": 1794481200}), "java", "java")
        self.assertIsNotNone(item.published_at.tzinfo)

    def test_duplicate_hh_ids_merge_directions_and_skills(self):
        scraper = HhVacancyScraper(max_pages=1)
        scraper.queries = [QUERIES[0], QUERIES[2], QUERIES[3]]
        with patch.object(scraper, "fetch_page", return_value=[hh_node()]):
            result = scraper.fetch_all()
        self.assertEqual(len(result.vacancies), 1)
        self.assertEqual(result.vacancies[0].directions, {"java", "fullstack"})
        self.assertIn("spring", result.vacancies[0].skills)

    def test_pagination_and_partial_failure(self):
        scraper = HhVacancyScraper()
        scraper.queries = [QUERIES[0]]
        with patch.object(scraper, "fetch_page", side_effect=[[hh_node()] * 100, HhError("HTTP 429")]) as fetch:
            result = scraper.fetch_all()
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(len(result.vacancies), 1)
        self.assertIn("HTTP 429", result.errors[0])
        self.assertEqual(result.successful_pages, 1)

    def test_transport_validates_json_and_reports_blocking(self):
        scraper = HhVacancyScraper()
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = json.dumps({"vacancySearchResult": {"vacancies": [hh_node()]}}).encode()
        with patch("vacancies.services.hh.urlopen", return_value=response) as transport:
            self.assertEqual(len(scraper.fetch_page("Java NOT JavaScript", 0, time.monotonic() + 10)), 1)
            self.assertIn("Java+NOT+JavaScript", transport.call_args.args[0].full_url)
        response.read.return_value = b'{"captcha":true}'
        with patch("vacancies.services.hh.urlopen", return_value=response), self.assertRaises(HhError):
            scraper.fetch_page("Java", 0, time.monotonic() + 10)
        with patch("vacancies.services.hh.urlopen", side_effect=HTTPError("https://hh.ru", 403, "Forbidden", {}, None)), self.assertRaisesRegex(HhError, "403"):
            scraper.fetch_page("Java", 0, time.monotonic() + 10)
        with patch("vacancies.services.hh.urlopen", side_effect=URLError("DNS")), self.assertRaises(HhError):
            scraper.fetch_page("Java", 0, time.monotonic() + 10)


class TrendTests(TestCase):
    now = datetime(2026, 11, 21, 12, tzinfo=dt_timezone.utc)

    def test_growth_decline_and_incomplete_period_exclusion(self):
        previous, current, end = period_windows("week", self.now)
        make_vacancy(1, previous)
        make_vacancy(2, current)
        make_vacancy(3, current + timedelta(days=2))
        make_vacancy(4, end)  # Current incomplete week must not count.
        trend = vacancy_trend(Vacancy.objects.all(), "week", self.now)
        self.assertEqual((trend["current"], trend["previous"]), (2, 1))
        self.assertEqual(trend["percentage"], Decimal("100.0"))
        self.assertEqual(trend["state"], "up")
        Vacancy.objects.filter(external_id__in=["2", "3"]).delete()
        trend = vacancy_trend(Vacancy.objects.all(), "week", self.now)
        self.assertEqual(trend["percentage"], Decimal("-100.0"))

    def test_zero_baseline_and_empty_sample(self):
        self.assertEqual(vacancy_trend(Vacancy.objects.all(), now=self.now)["state"], "empty")
        _, current, _ = period_windows("week", self.now)
        make_vacancy(1, current)
        trend = vacancy_trend(Vacancy.objects.all(), now=self.now)
        self.assertEqual(trend["state"], "insufficient")
        self.assertIsNone(trend["percentage"])

    def test_calendar_month_year_boundary_leap_year_and_moscow_midnight(self):
        previous, current, end = period_windows("month", datetime(2026, 1, 2, tzinfo=dt_timezone.utc))
        self.assertEqual((previous.year, previous.month, current.month, end.month), (2025, 11, 12, 1))
        previous, current, end = period_windows("month", datetime(2024, 3, 15, tzinfo=dt_timezone.utc))
        self.assertEqual((end - current).days, 29)
        _, current, end = period_windows("day", datetime(2026, 11, 21, 22, tzinfo=dt_timezone.utc))
        self.assertEqual((current.day, end.day), (21, 22))

    def test_multi_direction_vacancy_is_counted_once(self):
        java = Direction.objects.create(slug="java", name="Java")
        fullstack = Direction.objects.create(slug="fullstack", name="Fullstack")
        previous, current, _ = period_windows("week", self.now)
        for id, published in [(1, previous), (2, current)]:
            vacancy = make_vacancy(id, published)
            vacancy.directions.add(java, fullstack)
        trend = vacancy_trend(Vacancy.objects.filter(directions__in=[java, fullstack]), now=self.now)
        self.assertEqual((trend["current"], trend["previous"]), (1, 1))
        self.assertEqual(trend["percentage"], Decimal("0.0"))


class SyncTests(TestCase):
    def scraper(self, result):
        return Mock(fetch_all=Mock(return_value=result))

    def test_idempotent_upsert_retains_history_and_direction_membership(self):
        old = make_vacancy(999, timezone.now() - timedelta(days=60))
        item = parse_vacancy(hh_node(), "java", "java")
        run = sync_vacancies(scraper=self.scraper(FetchResult([item], [], 1)))
        self.assertEqual((run.status, run.fetched_count, run.created_count), ("completed", 1, 1))
        item.title = "Обновлённая вакансия"
        item.directions = {"fullstack"}
        item.skills = {"fullstack", "python"}
        run = sync_vacancies(scraper=self.scraper(FetchResult([item], [], 1)))
        self.assertEqual(run.created_count, 0)
        self.assertEqual(Vacancy.objects.count(), 2)
        vacancy = Vacancy.objects.get(external_id="123")
        self.assertEqual(vacancy.title, item.title)
        self.assertEqual(set(vacancy.directions.values_list("slug", flat=True)), {"java", "fullstack"})
        self.assertTrue({"java", "fullstack", "python"}.issubset(vacancy.skills))
        self.assertTrue(Vacancy.objects.filter(pk=old.pk).exists())

    def test_failed_and_partial_runs_do_not_erase_existing_data(self):
        make_vacancy(999, timezone.now())
        with self.assertLogs("vacancies.services.sync", level="ERROR"):
            run = sync_vacancies(scraper=self.scraper(FetchResult([], ["HTTP 403"], 0)))
        self.assertEqual(run.status, "failed")
        self.assertEqual(Vacancy.objects.count(), 1)
        item = parse_vacancy(hh_node(), "java", "java")
        run = sync_vacancies(scraper=self.scraper(FetchResult([item], ["HTTP 429"], 1)))
        self.assertEqual(run.status, "partial")
        self.assertIn("429", run.error)
        self.assertEqual(Vacancy.objects.count(), 2)

    def test_db_failure_rolls_back_entire_batch(self):
        item = parse_vacancy(hh_node(), "java", "java")
        with patch.object(Vacancy.objects, "update_or_create", side_effect=RuntimeError("database error")), self.assertLogs("vacancies.services.sync", level="ERROR"):
            run = sync_vacancies(scraper=self.scraper(FetchResult([item], [], 1)))
        self.assertEqual(run.status, "failed")
        self.assertEqual(Vacancy.objects.count(), 0)

    def test_db_lock_and_stale_run_recovery(self):
        run = SyncRun.objects.create()
        with self.assertRaises(SyncAlreadyRunning):
            sync_vacancies(scraper=self.scraper(FetchResult([], [], 1)))
        SyncRun.objects.filter(pk=run.pk).update(started_at=timezone.now() - timedelta(minutes=11))
        next_run = sync_vacancies(scraper=self.scraper(FetchResult([], [], 1)))
        self.assertEqual(next_run.status, "completed")
        run.refresh_from_db()
        self.assertEqual(run.status, "failed")

    def test_partial_cli_run_has_nonzero_exit_and_saved_result(self):
        run = SyncRun(status="partial", error="HTTP 429", fetched_count=2)
        with patch("vacancies.management.commands.sync_hh.sync_vacancies", return_value=run), self.assertRaises(CommandError):
            call_command("sync_hh", stdout=StringIO(), stderr=StringIO())
        with self.assertRaises(CommandError):
            call_command("sync_hh", max_pages=0, stdout=StringIO())


class VacancyPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("user@example.com", "strong-pass!728")
        cls.staff = get_user_model().objects.create_user("staff@example.com", "strong-pass!728", is_staff=True)
        cls.direction = Direction.objects.create(slug="java", name="Java")
        for i in range(14):
            vacancy = make_vacancy(i + 1, timezone.now() - timedelta(days=i), skills=["java", "spring"])
            vacancy.directions.add(cls.direction)

    def test_public_page_and_empty_authenticated_page(self):
        response = self.client.get("/?available=on")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="available"')
        self.assertContains(self.client.get(Vacancy.objects.first().get_absolute_url()), "Запланировать отклик")
        self.client.force_login(self.user)
        Vacancy.objects.all().delete()
        self.assertContains(self.client.get("/"), "Здесь появятся реальные вакансии")

    def test_filter_pagination_and_invalid_parameters_render(self):
        self.client.force_login(self.user)
        response = self.client.get("/?direction=java&q=spring")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["page_obj"]), 12)
        self.assertContains(response, "direction=java")
        self.assertContains(response, "Открыть на hh.ru")
        response = self.client.get("/?direction=java&page=2")
        self.assertEqual(len(response.context["page_obj"]), 2)
        response = self.client.get("/?grade=junior&city=Казань")
        self.assertEqual(response.context["page_obj"].paginator.count, 0)
        response = self.client.get("/?direction=unknown&period=unknown&page=bad")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)

    def test_sync_is_staff_and_post_only_and_csrf_protected(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(reverse("sync-vacancies")).status_code, 403)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("sync-vacancies")).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.staff)
        self.assertEqual(csrf_client.post(reverse("sync-vacancies")).status_code, 403)
        run = SyncRun(status="completed", fetched_count=10, created_count=2)
        with patch("vacancies.views.sync_vacancies", return_value=run):
            response = self.client.post(reverse("sync-vacancies"), follow=True)
        self.assertContains(response, "получено 10 вакансий")

    def test_untrusted_scraped_text_is_escaped(self):
        self.client.force_login(self.user)
        Vacancy.objects.filter(external_id="1").update(title='<script>alert("x")</script>')
        response = self.client.get("/")
        self.assertNotContains(response, '<script>alert("x")</script>')
        self.assertContains(response, "&lt;script&gt;")
