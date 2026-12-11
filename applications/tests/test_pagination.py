from datetime import timedelta
from urllib.parse import urlencode

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from vacancies.models import Vacancy
from ..models import Application


class PlanPaginationTests(TestCase):
    def test_numbered_link_preserves_filters_and_page_boundaries(self):
        user = User.objects.create_user(email="pagination@example.com")
        self.client.force_login(user)
        planned_day = timezone.localdate() + timedelta(days=1)
        for index in range(13):
            vacancy = Vacancy.objects.create(
                external_id=str(index), title=f"Инженер {index}", company="Команда",
                published_at=timezone.now(), url=f"https://hh.ru/vacancy/{index}",
            )
            Application.objects.create(user=user, vacancy=vacancy, scheduled_for=planned_day)

        url = reverse("application-list")
        params = {"q": "Инженер", "status": "active", "sort": "date_desc"}
        response = self.client.get(url, params)
        self.assertContains(response, "<title>Мои отклики · HH Radar</title>", html=True)
        self.assertContains(response, '<label for="id_date">Дата</label>', html=True)
        self.assertEqual(len(response.context["applications"]), 12)

        query = urlencode(params | {"page": 2})
        self.assertContains(
            response,
            f'<a class="button button-outline" href="?{query}" aria-label="Страница 2">2</a>',
            html=True,
        )
        self.assertEqual(len(self.client.get(f"{url}?{query}").context["applications"]), 1)
        self.assertEqual(self.client.get(url, params | {"page": 3}).status_code, 404)
        self.assertContains(self.client.get(url, {"q": "Несуществующая"}), "Планов по этим условиям нет")
