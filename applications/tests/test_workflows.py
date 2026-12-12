from datetime import timedelta
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from django.contrib import admin
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.forms import ProfileForm
from accounts.models import Profile, User
from applications.admin import ApplicationAdmin
from vacancies.models import Direction, Vacancy
from vacancies.directions import DIRECTION_NAMES
from vacancies.services.statistics import data_summary
from ..forms import ApplicationForm
from ..models import Application


def vacancy(pk, **kwargs):
    data = {"title": f"Java разработчик {pk}", "company": "Команда", "city": "Москва",
            "grade": "middle", "published_at": timezone.now() - timedelta(days=1),
            "url": f"https://hh.ru/vacancy/{pk}"}
    data.update(kwargs)
    return Vacancy.objects.create(external_id=str(pk), **data)


class ApplicationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("plans@example.com", "strong-pass!728")
        cls.other = User.objects.create_user("other@example.com", "strong-pass!728")
        cls.job = vacancy(1)
        cls.second_job = vacancy(2)

    def setUp(self):
        self.client.force_login(self.user)
        self.date = timezone.localdate() + timedelta(days=2)

    def data(self, job=None, **kwargs):
        return {"vacancy": (job or self.job).pk, "scheduled_for": self.date.isoformat(),
                "note": "Подготовить резюме", **kwargs}

    def test_create_edit_and_owner_is_assigned_by_server(self):
        response = self.client.post(reverse("application-create"), self.data(user=self.other.pk, status="completed"))
        application = Application.objects.get()
        self.assertRedirects(response, application.get_absolute_url())
        self.assertEqual(application.user, self.user)
        self.assertEqual(application.status, "active")
        edit_page = self.client.get(reverse("application-edit", args=[application.pk]))
        self.assertEqual(edit_page.context["form"]["vacancy"].value(), self.job.pk)
        response = self.client.post(reverse("application-edit", args=[application.pk]), self.data(note="Обновлено"))
        self.assertRedirects(response, application.get_absolute_url())
        application.refresh_from_db()
        self.assertEqual(application.note, "Обновлено")
        self.assertEqual(Application.objects.count(), 1)

    def test_past_invalid_date_and_cross_field_validation(self):
        for date in ((timezone.localdate() - timedelta(days=1)).isoformat(), "not-a-date"):
            response = self.client.post(reverse("application-create"), self.data(scheduled_for=date))
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        future_job = vacancy(3, published_at=timezone.now() + timedelta(days=20))
        response = self.client.post(reverse("application-create"), self.data(job=future_job))
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertEqual(Application.objects.count(), 0)

    def test_duplicate_blocked_cancelled_and_completed_do_not_block(self):
        self.client.post(reverse("application-create"), self.data())
        original = Application.objects.get()
        response = self.client.post(reverse("application-create"), self.data())
        self.assertContains(response, "уже есть активный план")
        original.cancel()
        self.client.post(reverse("application-create"), self.data())
        active = Application.objects.active().get()
        active.complete()
        self.client.post(reverse("application-create"), self.data())
        self.assertEqual(Application.objects.count(), 3)
        self.assertEqual(Application.objects.active().count(), 1)

    def test_edit_excludes_self_but_detects_other_conflict(self):
        first = Application.objects.create(user=self.user, vacancy=self.job, scheduled_for=self.date)
        Application.objects.create(user=self.user, vacancy=self.second_job, scheduled_for=self.date)
        response = self.client.post(reverse("application-edit", args=[first.pk]), self.data())
        self.assertEqual(response.status_code, 302)
        response = self.client.post(reverse("application-edit", args=[first.pk]), self.data(job=self.second_job))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "уже есть активный план")
        first.refresh_from_db()
        self.assertEqual(first.vacancy, self.job)

    def test_other_users_can_plan_same_vacancy_and_cannot_access_my_records(self):
        application = Application.objects.create(user=self.other, vacancy=self.job, scheduled_for=self.date)
        self.assertEqual(self.client.get(application.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(reverse("application-edit", args=[application.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("application-cancel", args=[application.pk])).status_code, 404)
        self.client.post(reverse("application-create"), self.data())
        self.assertEqual(Application.objects.count(), 2)

    def test_transitions_are_post_only_csrf_protected_and_retain_history(self):
        application = Application.objects.create(user=self.user, vacancy=self.job, scheduled_for=self.date)
        url = reverse("application-cancel", args=[application.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(url).status_code, 403)
        self.assertEqual(csrf_client.post(reverse("application-create"), self.data()).status_code, 403)
        self.assertEqual(csrf_client.post(reverse("application-edit", args=[application.pk]), self.data()).status_code, 403)
        self.client.post(url)
        application.refresh_from_db()
        self.assertEqual(application.status, "cancelled")
        self.assertEqual(Application.objects.count(), 1)
        self.assertFalse(application.complete())

    def test_database_constraint_protects_against_concurrent_duplicate_insert(self):
        Application.objects.create(user=self.user, vacancy=self.job, scheduled_for=self.date)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Application.objects.create(user=self.user, vacancy=self.job, scheduled_for=self.date)
        self.assertEqual(Application.objects.count(), 1)

    def test_db_error_is_shown_as_form_error_and_does_not_create_record(self):
        with patch("applications.views.save_application_form", side_effect=DatabaseError("private db info")):
            response = self.client.post(reverse("application-create"), self.data())
        self.assertContains(response, "Не удалось сохранить план")
        self.assertNotContains(response, "private db info")
        self.assertEqual(Application.objects.count(), 0)

    def test_integrity_race_is_shown_as_form_error(self):
        with patch("applications.views.save_application_form", side_effect=IntegrityError("duplicate")):
            response = self.client.post(reverse("application-create"), self.data())
        self.assertContains(response, "уже есть активный план")

    def test_own_list_filters_sort_pagination_and_foreign_rows_are_hidden(self):
        for i in range(14):
            Application.objects.create(user=self.user, vacancy=vacancy(100 + i), scheduled_for=self.date)
        Application.objects.create(user=self.other, vacancy=self.job, scheduled_for=self.date, note="PRIVATE_OTHER")
        response = self.client.get(reverse("application-list"), {"status": "active", "sort": "company", "page": 2})
        self.assertEqual(len(response.context["page_obj"]), 2)
        self.assertContains(response, "status=active")
        self.assertContains(response, "sort=company")
        self.assertNotContains(response, "PRIVATE_OTHER")
        self.assertEqual(self.client.get(reverse("application-list"), {"date": "bad"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("application-list"), {"sort": "user__password"}).context["page_obj"].paginator.count, 0)
        response = self.client.get(reverse("application-list"), {"date": self.date.isoformat()})
        self.assertEqual(response.context["page_obj"].paginator.count, 14)

    def test_querysets_projection_joins_and_status_statistics(self):
        first = Application.objects.create(user=self.user, vacancy=self.job, scheduled_for=self.date)
        second = Application.objects.create(user=self.user, vacancy=self.second_job, scheduled_for=self.date)
        second.cancel()
        self.assertEqual(Application.objects.for_user(self.user).for_date(self.date).active().count(), 1)
        stats = Application.objects.for_user(self.user).statistics()
        self.assertEqual((stats["active"], stats["cancelled"], stats["completed"]), (1, 1, 0))
        with self.assertNumQueries(1):
            loaded = Application.objects.with_related().get(pk=first.pk)
            self.assertEqual(loaded.vacancy.title, self.job.title)
            self.assertEqual(loaded.user.email, self.user.email)
        Application.objects.create(user=self.user, vacancy=vacancy(3), scheduled_for=timezone.localdate() - timedelta(days=1))
        with self.assertNumQueries(1):
            rows = list(Application.objects.for_user(self.user).for_cards())
            self.assertIn("company_name", rows[0])
            self.assertTrue(any(row["is_overdue"] for row in rows))

    def test_vacancy_availability_ignores_cancelled_and_other_users(self):
        own = Application.objects.create(user=self.user, vacancy=self.job, scheduled_for=self.date)
        Application.objects.create(user=self.other, vacancy=self.second_job, scheduled_for=self.date)
        response = self.client.get("/", {"available": "on"})
        self.assertEqual(response.context["page_obj"].paginator.count, 1)
        self.assertEqual(response.context["page_obj"].object_list[0].pk, self.second_job.pk)
        own.cancel()
        self.assertEqual(self.client.get("/", {"available": "on"}).context["page_obj"].paginator.count, 2)

    def test_archived_plan_is_not_editable_and_related_records_are_protected(self):
        application = Application.objects.create(user=self.user, vacancy=self.job, scheduled_for=self.date)
        application.cancel()
        self.assertRedirects(self.client.get(reverse("application-edit", args=[application.pk])), application.get_absolute_url())
        with self.assertRaises(ProtectedError):
            self.job.delete()
        with self.assertRaises(ProtectedError):
            self.user.delete()

    def test_notes_are_validated_and_escaped(self):
        form = ApplicationForm(self.data(note="invalid\x00note"), user=self.user)
        self.assertFalse(form.is_valid())
        application = Application.objects.create(user=self.user, vacancy=self.job, scheduled_for=self.date,
                                                 note='<script>alert("x")</script>')
        response = self.client.get(application.get_absolute_url())
        self.assertNotContains(response, '<script>alert("x")</script>')
        self.assertContains(response, "&lt;script&gt;")


class ProfileAndAdminTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.settings_override = override_settings(MEDIA_ROOT=self.tmp.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.addCleanup(self.tmp.cleanup)
        self.user = User.objects.create_user("profile@example.com", "strong-pass!728")
        self.admin = User.objects.create_superuser("admin2@example.com", "strong-pass!728")
        self.client.force_login(self.user)

    def image(self, name="avatar.png", size=(32, 32)):
        stream = BytesIO()
        Image.new("RGB", size, (40, 80, 120)).save(stream, "PNG")
        return SimpleUploadedFile(name, stream.getvalue(), content_type="image/png")

    def test_profile_get_does_not_create_row_upload_creates_uuid_path(self):
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)
        self.assertEqual(Profile.objects.count(), 0)
        self.client.post(reverse("profile"), {"bio": "Разработчик", "avatar": self.image("../same.png")})
        profile = Profile.objects.get(user=self.user)
        self.assertTrue(profile.avatar.name.startswith(f"avatars/{self.user.pk}/"))
        self.assertNotIn("same.png", profile.avatar.name)
        self.assertTrue(Path(profile.avatar.path).exists())
        self.assertEqual(profile.bio, "Разработчик")

    def test_invalid_image_and_large_image_are_rejected(self):
        fake = SimpleUploadedFile("test.png", b"not-an-image", content_type="image/png")
        response = self.client.post(reverse("profile"), {"avatar": fake})
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(Profile.objects.count(), 0)
        image = self.image()
        too_large = SimpleUploadedFile("large.png", image.read() + b"x" * (2 * 1024 * 1024), content_type="image/png")
        form = ProfileForm({}, {"avatar": too_large}, instance=Profile(user=self.user))
        self.assertFalse(form.is_valid())
        self.assertIn("2 МБ", str(form.errors))

    def test_replacement_deletes_old_image_after_commit(self):
        self.client.post(reverse("profile"), {"avatar": self.image()})
        old = Profile.objects.get(user=self.user).avatar.path
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("profile"), {"avatar": self.image()})
        profile = Profile.objects.get(user=self.user)
        self.assertFalse(Path(old).exists())
        self.assertTrue(Path(profile.avatar.path).exists())

    def test_profile_does_not_accept_owner_or_privilege_fields_and_is_csrf_protected(self):
        self.client.post(reverse("profile"), {"bio": "My bio", "user": self.admin.pk, "is_staff": "true"})
        self.assertEqual(Profile.objects.get().user, self.user)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_staff)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(reverse("profile"), {"bio": "changed"}).status_code, 403)

    def test_admin_pages_and_inline_configuration(self):
        self.client.force_login(self.admin)
        job = vacancy(100)
        for url in ("/admin/", "/admin/applications/application/", "/admin/applications/application/add/",
                    f"/admin/vacancies/vacancy/{job.pk}/change/", f"/admin/accounts/user/{self.user.pk}/change/",
                    "/admin/accounts/profile/add/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_bulk_actions_only_change_active_plans(self):
        date = timezone.localdate() + timedelta(days=1)
        active = Application.objects.create(user=self.user, vacancy=vacancy(1), scheduled_for=date)
        completed = Application.objects.create(user=self.user, vacancy=vacancy(2), scheduled_for=date, status="completed")
        model_admin = ApplicationAdmin(Application, admin.site)
        request = RequestFactory().post("/admin/")
        request.user = self.admin
        with patch.object(model_admin, "message_user"):
            model_admin.cancel_selected(request, Application.objects.all())
        active.refresh_from_db()
        completed.refresh_from_db()
        self.assertEqual(active.status, "cancelled")
        self.assertEqual(completed.status, "completed")


class ORMAndCatalogueTests(TestCase):
    def test_slug_stays_stable_and_generated_salary_span_refreshes(self):
        job = vacancy(1, salary_from=100, salary_to=160)
        self.assertEqual(job.salary_span, 60)
        old_slug = job.slug
        job.title = "Другое название"
        job.salary_to = 200
        job.save()
        job.refresh_from_db()
        self.assertEqual(job.slug, old_slug)
        self.assertEqual(job.salary_span, 100)
        user = User.objects.create_user("detail@example.com", "strong-pass!728")
        self.client.force_login(user)
        self.assertContains(self.client.get(job.get_absolute_url()), "Другое название")
        self.assertEqual(self.client.get("/vacancies/absent/").status_code, 404)

    def test_salary_groups_do_not_mix_currencies_and_empty_direction_is_preserved(self):
        Direction.objects.create(slug="empty", name="Без вакансий")
        vacancy(1, salary_from=100, salary_currency="RUR")
        vacancy(2, salary_from=200, salary_currency="RUR")
        vacancy(3, salary_from=5, salary_currency="USD")
        summary = data_summary()
        rows = {row["salary_currency"]: row for row in summary["salaries"]}
        self.assertEqual(rows["RUR"]["average"], 150)
        self.assertEqual(rows["RUR"]["total"], 300)
        self.assertEqual(rows["USD"]["average"], 5)
        self.assertEqual(summary["directions"].get(slug="empty").total, 0)

    def test_seed_is_idempotent_and_fixture_can_be_exported_and_loaded(self):
        output = StringIO()
        call_command("seed_reference_data", stdout=output)
        call_command("seed_reference_data", stdout=output)
        self.assertEqual(Direction.objects.count(), len(DIRECTION_NAMES))
        export = StringIO()
        call_command("dumpdata", "vacancies.Direction", stdout=export)
        with TemporaryDirectory() as directory:
            target = Path(directory) / "directions.json"
            target.write_text(export.getvalue())
            Direction.objects.all().delete()
            call_command("loaddata", str(target), stdout=StringIO())
        self.assertEqual(Direction.objects.count(), len(DIRECTION_NAMES))

    def test_dynamic_sort_validation_and_data_report_access(self):
        user = User.objects.create_user("sort@example.com", "strong-pass!728")
        vacancy(1, title="Zulu")
        second = vacancy(2, title="Alpha")
        self.client.force_login(user)
        self.assertEqual(self.client.get("/", {"sort": "title"}).context["page_obj"][0].pk, second.pk)
        self.assertEqual(self.client.get("/", {"sort": "user__password"}).context["page_obj"].paginator.count, 0)
        self.assertEqual(self.client.get(reverse("data-report")).status_code, 302)
        staff = User.objects.create_superuser("report@example.com", "strong-pass!728")
        self.client.force_login(staff)
        self.assertContains(self.client.get(reverse("data-report")), "Сводка сохранённых данных")


class DataMigrationTests(TransactionTestCase):
    def test_boolean_status_migration_preserves_foreign_keys_and_flags(self):
        executor = MigrationExecutor(connection)
        targets = executor.loader.graph.leaf_nodes()
        try:
            old_targets = [target for target in targets if target[0] != "applications"] + [("applications", "0001_initial")]
            executor.migrate(old_targets)
            apps = executor.loader.project_state(old_targets).apps
            OldUser = apps.get_model("accounts", "User")
            OldVacancy = apps.get_model("vacancies", "Vacancy")
            OldApplication = apps.get_model("applications", "Application")
            user = OldUser.objects.create(email="migration@example.com", password="!")
            date = timezone.localdate() + timedelta(days=1)
            for i, cancelled in ((1, False), (2, True)):
                job = OldVacancy.objects.create(external_id=str(900 + i), title="Migration test", slug=f"test-{i}",
                                                company="Test", grade="middle", city="Москва", published_at=timezone.now(),
                                                url=f"https://hh.ru/vacancy/{900+i}")
                OldApplication.objects.create(user_id=user.pk, vacancy_id=job.pk, scheduled_for=date, is_cancelled=cancelled)
            executor = MigrationExecutor(connection)
            executor.migrate(targets)
            rows = list(Application.objects.filter(user_id=user.pk).order_by("vacancy_id"))
            self.assertEqual([row.status for row in rows], ["active", "cancelled"])
            self.assertEqual([row.vacancy_id for row in rows], ["901", "902"])
        finally:
            MigrationExecutor(connection).migrate(targets)
