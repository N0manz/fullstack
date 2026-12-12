from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .analytics_forms import SkillsFilterForm
from .models import Direction, Vacancy
from .services.analytics import build_dashboard, item_stats, salary_stats, shift_period
from .services.trends import period_windows


class AnalyticsMathTests(SimpleTestCase):
    def test_percentage_points_are_calculated_before_rounding_shares(self):
        previous = [{"current": False, "previous": True} for _ in range(6)]
        current = [{"current": True, "previous": False} for _ in range(3)]
        values = item_stats([previous[0], current[0]], previous + current)
        self.assertEqual((values["current_share"], values["previous_share"]), (33.3, 16.7))
        self.assertEqual(values["change_pp"], 16.7)

    def test_calendar_year_month_and_moscow_boundaries(self):
        now = datetime(2026, 12, 31, 22, tzinfo=dt_timezone.utc)  # Already 2027 in Moscow.
        previous, current, end = period_windows("year", now)
        self.assertEqual((previous.year, current.year, end.year), (2025, 2026, 2027))
        self.assertEqual(end.hour, 0)
        self.assertEqual(shift_period(end, "month", -1).strftime("%Y-%m-%d"), "2026-12-01")
        self.assertEqual(shift_period(end, "month", -13).strftime("%Y-%m-%d"), "2025-12-01")
        self.assertEqual(shift_period(end, "year", -2), previous)

    def test_salaries_never_mix_currencies_taxes_or_incomplete_ranges(self):
        def row(low, high, currency="RUR", gross=True):
            return {"salary_from": low, "salary_to": high, "salary_currency": currency, "salary_gross": gross}

        result = salary_stats([
            row(100, 200), row(300, 500, "RUB"), row(500, 700, gross=False),
            row(1000, 2000, "USD"), row(100, None), row(800, 400),
        ])
        indexed = {(item["currency"], item["gross"]): item for item in result}
        self.assertEqual(len(indexed), 3)
        self.assertEqual(indexed["RUB", True]["median"], 275)
        self.assertEqual(indexed["RUB", True]["count"], 2)
        self.assertEqual(indexed["RUB", False]["median"], 600)
        self.assertEqual(indexed["USD", True]["median"], 1500)


class DashboardTests(TestCase):
    now = datetime(2026, 11, 25, 12, tzinfo=dt_timezone.utc)

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("analytics@example.test")
        cls.directions = {key: Direction.objects.create(slug=key, name=key.title())
                          for key in ("java", "react", "fullstack")}
        previous, current, end = period_windows("week", cls.now)
        cls.previous, cls.current, cls.end = previous, current, end
        cls.create(1, previous, ["java", "spring", "react", "java"], ["java", "fullstack"])
        cls.create(2, previous + timedelta(days=1), ["javascript"], ["react"])
        cls.create(3, current, ["java", "spring", "react", "python", "django", "nestjs"], ["java", "fullstack"])
        cls.create(4, current + timedelta(days=1), ["react", "javascript"], ["react"])
        cls.create(5, current + timedelta(days=2), ["java"], ["java"])
        cls.create(6, end + timedelta(days=1), ["java", "react", "nodejs"], ["fullstack"])
        cls.create(7, cls.now + timedelta(days=1), ["java"], ["java"])
        cls.create(8, end - timedelta(weeks=13), ["python"], ["fullstack"])

    @classmethod
    def create(cls, pk, published, skills, directions, **overrides):
        values = {"title": f"Developer {pk}", "company": "Команда", "city": "Москва", "grade": "middle",
                  "url": f"https://hh.ru/vacancy/{pk}", "skills": skills, "published_at": published}
        values.update(overrides)
        vacancy = Vacancy.objects.create(external_id=str(pk), **values)
        vacancy.directions.add(*(cls.directions[key] for key in directions))
        return vacancy

    def build(self, kind="demand", **values):
        return build_dashboard(Vacancy.objects.all(), {"period": "week", **values}, kind, now=self.now)

    def test_demand_deduplicates_many_to_many_and_excludes_future_and_old_dates(self):
        data = self.build()
        self.assertEqual((data["total"], data["current"], data["previous"]), (6, 3, 2))
        self.assertEqual(data["change"], Decimal("50.0"))
        counts = {row["key"]: row["count"] for row in data["directions"]}
        self.assertEqual(counts, {"java": 3, "react": 2, "fullstack": 3})
        self.assertEqual(sum(counts.values()), 8)  # Overlap is real; global total stays six.
        self.assertEqual(sum(sum(series["values"]) for series in data["demand_chart"]["series"]), 8)
        self.assertTrue(data["demand_chart"]["rows"][-1]["partial"])

    def test_skill_growth_is_distinct_from_share_change_and_does_not_include_current_week(self):
        data = self.build("skills", skill="java")
        skill = data["selected"]
        self.assertEqual((skill["count"], skill["current"], skill["previous"]), (4, 2, 1))
        self.assertEqual(skill["change"], Decimal("100.0"))
        self.assertEqual((skill["current_share"], skill["previous_share"], skill["change_pp"]), (66.7, 50.0, 16.7))
        self.assertEqual(data["skill_count_chart"]["series"][0]["values"][-1], 1)
        self.assertEqual(data["skill_share_chart"]["series"][0]["values"][-1], 100.0)
        self.assertIsNone(data["skill_share_chart"]["series"][0]["values"][0])
        self.assertEqual({row["id"] for row in data["latest"]}, {"1", "3", "5", "6"})

    def test_zero_baseline_is_not_fake_growth_and_decline_can_be_minus_100(self):
        data = self.build("skills", skill="python")
        self.assertEqual((data["selected"]["current"], data["selected"]["previous"]), (1, 0))
        self.assertIsNone(data["selected"]["change"])
        data = build_dashboard(Vacancy.objects.filter(pk="1"), {"period": "week", "skill": "java"}, "skills", self.now)
        self.assertEqual(data["selected"]["change"], Decimal("-100.0"))

    def test_population_filters_change_denominator_and_radar_selection(self):
        data = self.build("skills", direction="fullstack", grade="middle", city="Моск", skill="java",
                          compare=["java", "react", "spring"])
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["selected"]["share"], 100.0)
        self.assertEqual([item["key"] for item in data["tracked"]], ["java", "react", "spring"])
        self.assertEqual(len(data["radar"]["axes"]), 3)
        self.assertIsNone(self.build("skills", compare=["java", "react"])["radar"])

    def test_fullstack_groups_and_matrix_do_not_double_count_group_members(self):
        data = self.build("fullstack")
        self.assertEqual(data["total"], 3)
        java = next(row for row in data["backend"] if row["key"] == "java")
        self.assertEqual(java["count"], 3)  # java + spring count as one group per vacancy.
        cell = next(cell for row in data["matrix"] for cell in row["cells"]
                    if cell["frontend"] == "react" and cell["backend"] == "java")
        self.assertEqual(cell["count"], 3)
        self.assertEqual(data["with_both"], 3)
        filtered = self.build("fullstack", frontend="react", backend="python")
        self.assertEqual([row["id"] for row in filtered["latest"]], ["3"])
        self.assertEqual(filtered["total"], 1)

    def test_js_fallback_requires_absent_framework_and_nuxt_belongs_to_vue(self):
        self.create(9, self.current, ["nuxt", "typescript", "django"], ["fullstack"])
        self.create(10, self.current, ["typescript", "nodejs"], ["fullstack"])
        fallback = self.build("fullstack", frontend="ts_js")
        self.assertEqual([row["id"] for row in fallback["latest"]], ["10"])
        vue = self.build("fullstack", frontend="vue")
        self.assertEqual([row["id"] for row in vue["latest"]], ["9"])

    def test_loading_memberships_does_not_cause_one_query_per_vacancy(self):
        with self.assertNumQueries(2):
            self.build("fullstack")

    def test_public_get_only_pages_and_invalid_filters(self):
        for name in ("dashboard-demand", "dashboard-skills", "dashboard-fullstack"):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200)
        self.client.force_login(self.user)
        for name in ("dashboard-demand", "dashboard-skills", "dashboard-fullstack"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
            self.assertEqual(self.client.post(reverse(name)).status_code, 405)
        response = self.client.get(reverse("dashboard-skills"), {"period": "bad", "skill": "<script>"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["valid_filters"])
        self.assertEqual(response.context["data"]["total"], 0)
        self.assertNotContains(response, "<script>")

    def test_complete_skill_breakdown_and_yearly_empty_history_render(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("dashboard-skills"), {"skill": "python", "period": "year"})
        self.assertContains(response, "Все навыки в выборке")
        self.assertContains(response, "Python")
        self.assertContains(response, "Нет базы")
        self.assertIsNone(response.context["data"]["selected"]["change"])
        Vacancy.objects.all().delete()
        self.assertContains(self.client.get(reverse("dashboard-fullstack")), "Для аналитики нужны вакансии")

    def test_comparison_selection_is_validated(self):
        valid = SkillsFilterForm({"period": "week", "compare": ["java", "react", "sql"]})
        self.assertTrue(valid.is_valid())
        excessive = SkillsFilterForm({"period": "week", "compare": ["java", "react", "sql", "python", "vue", "git", "docker"]})
        self.assertFalse(excessive.is_valid())
        self.assertIn("compare", excessive.errors)
        duplicate = SkillsFilterForm({"period": "week", "compare": ["java", "java", "react"]})
        self.assertTrue(duplicate.is_valid())
        self.assertEqual(duplicate.cleaned_data["compare"], ["java", "react"])

    def test_links_keep_scope_for_skill_and_stack_vacancy_lists(self):
        self.client.force_login(self.user)
        with patch("vacancies.services.analytics.timezone.now", return_value=self.now):
            response = self.client.get(reverse("dashboard-fullstack"), {"frontend": "react", "backend": "python"})
            listing = self.client.get(response.context["vacancies_url"])
            self.assertEqual(listing.context["page_obj"].paginator.count, 1)
            self.assertEqual(listing.context["page_obj"][0].pk, "3")
            response = self.client.get(reverse("dashboard-skills"), {"skill": "java"})
            listing = self.client.get(response.context["vacancies_url"])
            self.assertEqual(listing.context["page_obj"].paginator.count, 4)  # javascript excluded.
            for row in response.context["data"]["skills"]:
                self.assertIn(f"skill={row['key']}", row["href"])

    def test_unknown_or_reversed_list_filters_do_not_raise_server_errors(self):
        self.client.force_login(self.user)
        for query in ({"frontend": "bad"}, {"date_from": "2026-12-01", "date_to": "2026-11-01"}):
            response = self.client.get(reverse("vacancy-list"), query)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
