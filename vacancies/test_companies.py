from datetime import datetime, timezone as dt_timezone
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
import json
import time

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse

from .companies import COMPANIES, classify_company, company_identity
from .models import Direction, SyncRun, Vacancy
from .services.analytics import build_dashboard
from .services.hh import ALL_QUERIES, FetchResult, HhVacancyScraper, parse_vacancy
from .services.queries import QUERIES
from .services.sync import sync_vacancies
from .services.trends import period_windows
from .tests.test_vacancies import hh_node, make_vacancy


class CompanyIdentityTests(SimpleTestCase):
    def test_legacy_brand_names_include_it_departments_and_legal_prefixes(self):
        examples = {
            'ООО «Яндекс»': 'yandex', 'Yandex. Fintech': 'yandex',
            'Сбер. IT': 'sber', 'ПАО СБЕРБАНК': 'sber', 'Sber IT': 'sber',
            'Т-Банк. ИТ. Разработка': 'tbank', 'Тинькофф Банк': 'tbank', 'T‑Bank': 'tbank',
            'АО «АЛЬФА-БАНК»': 'alfabank', 'Альфа Банк. ИТ-специалисты': 'alfabank',
            'Alfa-Bank': 'alfabank',
        }
        for name, expected in examples.items():
            with self.subTest(name=name):
                self.assertEqual(classify_company(name), expected)
        for name in ('АльфаМилк', 'АльфаСтрахование. ИТ', 'Альфа-Селлер Технологии',
                     'Партнёр Яндекса', 'Яндексоид', 'СберЛизинг', 'SberTech', 'Альфа-Деньги'):
            with self.subTest(unrelated=name):
                self.assertEqual(classify_company(name), '')

    def test_employer_id_is_authoritative_even_when_visible_name_is_department(self):
        self.assertEqual(classify_company('Финтех', '1740'), 'yandex')
        self.assertEqual(classify_company('Центр разработки', '3529'), 'sber')
        self.assertEqual(classify_company('Яндекс', '999999'), '')
        for key, company in COMPANIES.items():
            self.assertEqual(classify_company('Нейтральное название', company.employer_id), key)

    def test_parser_keeps_hh_id_separate_from_visible_name(self):
        item = parse_vacancy(hh_node(company={'id': 1740, 'name': 'Яндекс', 'visibleName': 'Финтех'}), 'java', 'java')
        self.assertEqual((item.company, item.hh_employer_id), ('Финтех', '1740'))
        self.assertEqual(parse_vacancy(hh_node(company={'id': True}), 'java', 'java').hh_employer_id, '')

    def test_targeted_requests_send_employer_id_and_keep_original_generic_queries(self):
        generic = HhVacancyScraper()
        targeted = HhVacancyScraper(companies=['yandex'], max_pages=1)
        self.assertEqual(generic.queries, list(ALL_QUERIES))
        self.assertEqual([q for q in generic.queries if q in QUERIES], list(QUERIES))
        self.assertEqual(len(targeted.queries), len(ALL_QUERIES))
        self.assertEqual([(q[0], q[1], q[3]) for q in targeted.queries], [(q[0], q[1], q[3]) for q in ALL_QUERIES])
        self.assertTrue(all('NAME:' not in q[2] for q in targeted.queries if q[0] in ('java', 'react')))
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = json.dumps({'vacancySearchResult': {'vacancies': []}}).encode()
        with patch('vacancies.services.hh.urlopen', return_value=response) as transport:
            targeted.fetch_page('Java', 0, time.monotonic() + 10, employer_id='1740')
        query = parse_qs(urlsplit(transport.call_args.args[0].full_url).query)
        self.assertEqual(query['employer_id'], ['1740'])
        self.assertEqual(query['text'], ['Java'])

    def test_targeted_response_rejects_other_employers(self):
        scraper = HhVacancyScraper(companies=['yandex'], max_pages=1)
        correct = hh_node(company={'id': 1740, 'visibleName': 'Финтех'})
        other = hh_node(id=456, company={'id': 80, 'visibleName': 'Яндекс'})
        with patch.object(scraper, 'fetch_page', return_value=[correct, other]):
            result = scraper.run_query(scraper.queries[0], time.monotonic() + 10, employer_id='1740')
        self.assertEqual([item.external_id for item in result.vacancies], ['123'])
        self.assertEqual(len(result.errors), 1)


class CompanyDashboardTests(TestCase):
    now = datetime(2026, 11, 25, 12, tzinfo=dt_timezone.utc)

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('company-user@example.test')
        cls.staff = get_user_model().objects.create_user('company-staff@example.test', is_staff=True)
        cls.direction = Direction.objects.create(slug='java', name='Java')
        previous, current, _ = period_windows('week', cls.now)
        cls.current = current
        for pk, published, company, skills, employer_id in (
            (1, previous, 'Сбер. IT', ['java'], ''),
            (2, previous, 'Сбер. IT', ['python'], ''),
            (3, current, 'Сбер. IT', ['java'], '3529'),
            (4, current, 'Сбер. IT', ['java'], ''),
            (5, current, 'Сбер. IT', ['python'], ''),
            (6, current, 'Финтех', ['java'], '1740'),
            (7, previous, 'Т-Банк. ИТ. Разработка', ['java'], '78638'),
            (8, current, 'Альфа-Банк. ИТ-специалисты', ['java'], '80'),
            (9, current, 'АльфаМилк', ['java'], ''),
        ):
            vacancy = make_vacancy(pk, published, skills=skills, hh_employer_id=employer_id)
            vacancy.company = company
            vacancy.save(update_fields=['company'])
            vacancy.directions.add(cls.direction)

    def test_company_filters_demand_and_skill_denominator(self):
        values = {'period': 'week', 'company': 'sber', 'skill': 'java'}
        data = build_dashboard(Vacancy.objects.all(), values, 'skills', now=self.now)
        self.assertEqual((data['total'], data['current'], data['previous']), (5, 3, 2))
        self.assertEqual(data['selected']['count'], 3)
        self.assertEqual(data['selected']['share'], 60.0)
        self.assertEqual(data['selected']['change'], 100)
        self.assertEqual(data['selected']['change_pp'], 16.7)
        demand = build_dashboard(Vacancy.objects.all(), {'period': 'week'}, now=self.now)
        counts = {row['key']: row['count'] for row in demand['companies']}
        self.assertEqual(counts, {'yandex': 1, 'sber': 5, 'tbank': 1, 'alfabank': 1,
                                  company_identity('АльфаМилк'): 1})

    def test_all_dashboards_and_links_preserve_company(self):
        self.client.force_login(self.user)
        for kind in ('demand', 'skills', 'fullstack'):
            response = self.client.get(reverse(f'dashboard-{kind}'), {'company': 'sber', 'skill': 'java'})
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'Все графики и доли навыков рассчитаны внутри выбранной компании')
            self.assertIn('company=sber', response.context['vacancies_url'])
            for name in ('demand_url', 'skills_url', 'fullstack_url'):
                self.assertIn('company=sber', response.context[name])
            for row in response.context['data']['skills']:
                self.assertIn('company=sber', row['href'])

    def test_company_and_skill_filter_pagination_keep_only_matching_records(self):
        self.client.force_login(self.user)
        for pk in range(20, 36):
            vacancy = make_vacancy(pk, self.current, skills=['java'])
            vacancy.company = 'Сбербанк'
            vacancy.save(update_fields=['company'])
        first = self.client.get(reverse('vacancy-list'), {'company': 'sber', 'skill': 'java'})
        self.assertEqual(first.context['page_obj'].paginator.count, 19)
        self.assertContains(first, 'company=sber')
        self.assertContains(first, 'skill=java&amp;company=sber')
        second = self.client.get(reverse('vacancy-list'), {'company': 'sber', 'skill': 'java', 'page': 2})
        self.assertEqual(len(second.context['page_obj']), 7)
        self.assertTrue(all(v.company_key == 'sber' and 'java' in v.skills for v in second.context['page_obj']))
        detail = self.client.get(Vacancy.objects.get(pk='3').get_absolute_url())
        self.assertContains(detail, 'skill=java&amp;company=sber')

    def test_unknown_company_and_empty_sample_are_honest(self):
        self.client.force_login(self.user)
        invalid = self.client.get(reverse('dashboard-skills'), {'company': 'unknown'})
        self.assertFalse(invalid.context['valid_filters'])
        self.assertEqual(invalid.context['data']['total'], 0)
        empty = self.client.get(reverse('dashboard-demand'), {'company': 'yandex', 'city': 'Несуществующий город'})
        self.assertContains(empty, 'по этим фильтрам публикаций пока нет')
        self.assertIsNone(empty.context['data']['change'])
        self.assertEqual(self.client.get('/?company=alfabank').context['page_obj'].paginator.count, 1)

    def test_web_sync_uses_selected_company_and_returns_to_dashboard_safely(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(reverse('sync-vacancies'), {'company': 'yandex'}).status_code, 403)
        self.client.force_login(self.staff)
        run = SyncRun(status='completed', fetched_count=1, created_count=1)
        next_url = reverse('dashboard-skills') + '?company=yandex&skill=java'
        with patch('vacancies.views.sync_vacancies', return_value=run) as sync:
            response = self.client.post(reverse('sync-vacancies'), {'company': 'yandex', 'next': next_url})
            sync.assert_called_once_with(user=self.staff, companies=['yandex'], max_pages=1)
            self.assertEqual(response.url, next_url)
        with patch('vacancies.views.sync_vacancies', return_value=run):
            response = self.client.post(reverse('sync-vacancies'), {'company': 'sber', 'next': 'https://evil.example/'})
            self.assertEqual(response.url, reverse('vacancy-list'))
        with patch('vacancies.views.sync_vacancies') as sync:
            self.client.post(reverse('sync-vacancies'), {'company': 'unknown'})
            sync.assert_not_called()

    def test_upsert_stores_id_and_does_not_erase_it_on_sparse_payload(self):
        item = parse_vacancy(hh_node(id=1234, company={'id': 1740, 'visibleName': 'Финтех'}), 'java', 'java')
        scraper = Mock(fetch_all=Mock(return_value=FetchResult([item], [], 1)))
        sync_vacancies(scraper=scraper, companies=['yandex'])
        vacancy = Vacancy.objects.get(pk='1234')
        self.assertEqual((vacancy.hh_employer_id, vacancy.company_key, vacancy.company), ('1740', 'yandex', 'Финтех'))
        item.hh_employer_id = ''
        sync_vacancies(scraper=scraper)
        vacancy.refresh_from_db()
        self.assertEqual((vacancy.hh_employer_id, vacancy.company_key), ('1740', 'yandex'))
        self.assertTrue(Vacancy.objects.filter(pk='1').exists())


class CompanyMigrationTests(TransactionTestCase):
    def test_backfill_preserves_vacancies_skills_and_memberships(self):
        executor = MigrationExecutor(connection)
        targets = executor.loader.graph.leaf_nodes()
        old_targets = [target for target in targets if target[0] != 'vacancies'] + [('vacancies', '0003_alter_vacancy_city')]
        try:
            executor.migrate(old_targets)
            apps = executor.loader.project_state(old_targets).apps
            OldVacancy = apps.get_model('vacancies', 'Vacancy')
            OldDirection = apps.get_model('vacancies', 'Direction')
            direction = OldDirection.objects.create(slug='java', name='Java')
            published = datetime(2026, 11, 20, tzinfo=dt_timezone.utc)
            for pk, company in (('901', 'Сбер. IT'), ('902', 'Альфа-Банк. ИТ-специалисты'), ('903', 'АльфаМилк')):
                vacancy = OldVacancy.objects.create(external_id=pk, slug='test-' + pk, title='Developer',
                                                    company=company, grade='middle', city='Москва', skills=['java', 'sql'],
                                                    published_at=published, url='https://hh.ru/vacancy/' + pk)
                vacancy.directions.add(direction)
            MigrationExecutor(connection).migrate(targets)
            self.assertEqual(list(Vacancy.objects.order_by('pk').values_list('company_key', flat=True)),
                             ['sber', 'alfabank', company_identity('АльфаМилк')])
            for vacancy in Vacancy.objects.all():
                self.assertEqual(vacancy.skills, ['java', 'sql'])
                self.assertEqual(vacancy.published_at, published)
                self.assertEqual(list(vacancy.directions.values_list('pk', flat=True)), ['java'])
                self.assertEqual(vacancy.hh_employer_id, '')
        finally:
            MigrationExecutor(connection).migrate(targets)
