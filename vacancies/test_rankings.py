from datetime import timedelta
import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from .companies import company_catalog, company_identity, employer_id_for_key, reconcile_company_identities
from .directions import DIRECTION_NAMES
from .forms import CompanySyncForm, VacancyFilterForm
from .models import Direction, Vacancy
from .services.analytics import build_dashboard
from .services.hh import ALL_QUERIES, BASE_QUERIES, HhVacancyScraper, infer_skills, parse_vacancy
from .services.queries import QUERIES
from .skills import SKILLS
from .tests.test_vacancies import hh_node


class ExpandedParserTests(SimpleTestCase):
    def test_all_twenty_directions_have_a_base_query_before_skill_queries(self):
        self.assertEqual(len(DIRECTION_NAMES), 20)
        self.assertEqual({q[0] for q in BASE_QUERIES}, set(DIRECTION_NAMES))
        self.assertEqual(len(BASE_QUERIES), len(DIRECTION_NAMES))
        self.assertEqual(list(ALL_QUERIES[:20]), list(BASE_QUERIES))
        self.assertEqual([q for q in ALL_QUERIES if q in QUERIES], list(QUERIES))
        scraper = HhVacancyScraper(base_only=True, directions=['python', 'qa'])
        self.assertEqual({q[0] for q in scraper.queries}, {'python', 'qa'})
        self.assertEqual(len(scraper.queries), 2)

    def test_skills_for_new_roles_and_sparse_payloads_have_valid_identifiers(self):
        skills = infer_skills('QA Automation Python Selenium', 'SQL, Linux, Playwright, Docker', 'qa')
        self.assertTrue({'testing', 'python', 'selenium', 'sql', 'linux', 'playwright', 'docker'} <= skills)
        self.assertTrue(skills <= SKILLS.keys())
        self.assertEqual(infer_skills('iOS Swift developer', '', 'ios'), {'swift'})
        self.assertNotIn('java', infer_skills('JavaScript developer', 'Django', 'frontend'))
        item = parse_vacancy(hh_node(name='Python developer'), 'python', 'pytest')
        self.assertTrue({'python', 'pytest'} <= item.skills)
        item = parse_vacancy(hh_node(name='DevOps engineer'), 'devops', '')
        self.assertNotIn('', item.skills)
        self.assertTrue(item.skills <= SKILLS.keys())

    def test_targeted_scraper_supports_any_known_hh_id_and_rejects_another_employer(self):
        scraper = HhVacancyScraper(companies=['hh-64174'], directions=['python'], base_only=True)
        correct = hh_node(company={'id': 64174, 'visibleName': '2ГИС.RnD'})
        incorrect = hh_node(id=456, company={'id': 999, 'visibleName': '2ГИС.RnD'})
        with patch.object(scraper, 'fetch_page', return_value=[correct, incorrect]):
            result = scraper.run_query(scraper.queries[0], time.monotonic() + 10, '64174')
        self.assertEqual([v.hh_employer_id for v in result.vacancies], ['64174'])
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(employer_id_for_key('hh-64174'), '64174')
        with self.assertRaises(ValueError):
            employer_id_for_key('name-unknown')


class RankingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('rankings@example.test')
        cls.now = timezone.now()
        cls.directions = {key: Direction.objects.create(slug=key, name=name)
                          for key, name in DIRECTION_NAMES.items()}
        keys = list(DIRECTION_NAMES)
        for employer in range(12):
            for index in range(employer + 1):
                vacancy = Vacancy.objects.create(
                    external_id=f'{employer}-{index}', title=f'Вакансия {employer}-{index}',
                    company=f'Работодатель {employer:02d}', hh_employer_id=str(1000 + employer),
                    grade='middle', city='Москва', skills=['python', 'sql'], published_at=cls.now - timedelta(days=1),
                    url='https://hh.ru/vacancy/1',
                )
                vacancy.directions.add(cls.directions[keys[employer]])

    def setUp(self):
        self.client.force_login(self.user)

    def test_ranking_takes_real_top_ten_and_keeps_full_population_denominator(self):
        data = build_dashboard(Vacancy.objects.all(), {'period': 'week'}, now=self.now)
        self.assertEqual(data['total'], 78)
        self.assertEqual(data['company_count'], 12)
        self.assertEqual(data['direction_count'], 12)
        self.assertEqual([x['count'] for x in data['companies']], list(range(12, 2, -1)))
        self.assertEqual([x['count'] for x in data['directions']], list(range(12, 2, -1)))
        self.assertEqual(data['companies'][0]['key'], 'hh-1011')
        self.assertEqual(data['companies'][0]['share'], round(12 / 78 * 100, 1))
        self.assertEqual(len({x['color'] for x in data['companies_chart']['series']}), 10)

    def test_company_and_direction_filters_rerank_and_all_links_are_followable(self):
        response = self.client.get(reverse('dashboard-demand'))
        self.assertContains(response, 'Топ-10 компаний по числу вакансий')
        self.assertContains(response, 'Топ-10 направлений по числу вакансий')
        link = response.context['data']['companies'][0]['href']
        selected = self.client.get(link)
        self.assertEqual(selected.context['selected_company'].key, 'hh-1011')
        self.assertEqual(selected.context['data']['total'], 12)
        self.assertEqual(len(selected.context['data']['companies']), 1)
        self.assertContains(selected, 'https://hh.ru/employer/1011')
        form = VacancyFilterForm({'company': 'hh-1011', 'direction': 'devops'})
        self.assertTrue(form.is_valid(), form.errors)
        listing = self.client.get(reverse('vacancy-list'), {'company': 'hh-1011'})
        self.assertEqual(listing.context['page_obj'].paginator.count, 12)

    def test_company_api_defaults_to_ten_and_paginates_rest_of_dynamic_catalogue(self):
        response = self.client.get('/api/v1/companies/')
        data = response.json()
        self.assertEqual((data['count'], data['page_size']), (12, 10))
        self.assertEqual(len(data['results']), 10)
        self.assertEqual(data['results'][0]['key'], 'hh-1011')
        second = self.client.get(data['next']).json()
        self.assertEqual(len(second['results']), 2)
        self.assertIsNone(second['next'])

    def test_same_id_with_different_labels_and_multiple_directions_is_counted_once(self):
        vacancy = Vacancy.objects.get(external_id='11-0')
        vacancy.company = 'ИТ-подразделение'
        vacancy.save(update_fields=['company'])
        vacancy.directions.add(self.directions['java'])
        catalogue = company_catalog()
        self.assertEqual(catalogue['hh-1011'].vacancy_count, 12)
        data = build_dashboard(Vacancy.objects.all(), {'period': 'week'}, now=self.now)
        self.assertEqual(data['companies'][0]['count'], 12)
        self.assertEqual(data['total'], 78)
        self.assertEqual(vacancy.get_company_key_display(), 'ИТ-подразделение')

    def test_legacy_name_reconciliation_only_uses_unambiguous_normalized_names(self):
        legacy = Vacancy.objects.create(external_id='legacy', title='Old', company='ООО Новая компания',
                                        grade='middle', city='Москва', published_at=self.now, url='https://hh.ru/')
        self.assertTrue(legacy.company_key.startswith('name-'))
        self.assertGreater(len(legacy.company_key), 20)
        fresh = Vacancy.objects.create(external_id='fresh', title='Fresh', company='новая компания',
                                       hh_employer_id='555', grade='middle', city='Москва',
                                       published_at=self.now, url='https://hh.ru/')
        reconcile_company_identities()
        legacy.refresh_from_db()
        self.assertEqual((legacy.hh_employer_id, legacy.company_key), ('555', fresh.company_key))
        ambiguous = Vacancy.objects.create(external_id='ambiguous', title='Old', company='Тёзки',
                                           grade='middle', city='Москва', published_at=self.now, url='https://hh.ru/')
        for index in ('666', '777'):
            Vacancy.objects.create(external_id=index, title='Different companies', company='Тёзки',
                                   hh_employer_id=index, grade='middle', city='Москва',
                                   published_at=self.now, url='https://hh.ru/')
        reconcile_company_identities()
        ambiguous.refresh_from_db()
        self.assertEqual(ambiguous.hh_employer_id, '')
        self.assertEqual(ambiguous.company_key, company_identity('Тёзки'))
        self.assertFalse(CompanySyncForm({'company': ambiguous.company_key}).is_valid())


class EmployerMigrationTests(TransactionTestCase):
    def test_new_company_keys_backfill_without_changing_history_and_survive_reverse_migration(self):
        executor = MigrationExecutor(connection)
        targets = executor.loader.graph.leaf_nodes()
        old_targets = [x for x in targets if x[0] != 'vacancies'] + [('vacancies', '0004_vacancy_company_identity')]
        try:
            executor.migrate(old_targets)
            apps = executor.loader.project_state(old_targets).apps
            old_vacancy = apps.get_model('vacancies', 'Vacancy')
            old_direction = apps.get_model('vacancies', 'Direction')
            direction = old_direction.objects.create(slug='python', name='Python')
            published = timezone.now() - timedelta(days=10)
            for key, employer_id in (('old', ''), ('new', '9999')):
                item = old_vacancy.objects.create(external_id=key, slug=key, title='Developer',
                                                  company='Компания с историей', hh_employer_id=employer_id,
                                                  grade='middle', city='Москва', skills=['python', 'sql'],
                                                  published_at=published, url='https://hh.ru/')
                item.directions.add(direction)
            MigrationExecutor(connection).migrate(targets)
            for item in Vacancy.objects.all():
                self.assertEqual((item.company_key, item.hh_employer_id), ('hh-9999', '9999'))
                self.assertEqual(item.published_at, published)
                self.assertEqual(item.skills, ['python', 'sql'])
                self.assertEqual(list(item.directions.values_list('slug', flat=True)), ['python'])
            MigrationExecutor(connection).migrate(old_targets)
            old_apps = MigrationExecutor(connection).loader.project_state(old_targets).apps
            self.assertTrue(all(not key for key in old_apps.get_model('vacancies', 'Vacancy').objects.values_list('company_key', flat=True)))
        finally:
            MigrationExecutor(connection).migrate(targets)
