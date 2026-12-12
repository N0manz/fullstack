from datetime import timedelta
import json
from unittest.mock import patch
from urllib.parse import urlencode

from django.db import DatabaseError, IntegrityError, connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import resolve, reverse
from django.utils import timezone

from accounts.models import User
from applications.models import Application
from vacancies.models import Direction, Vacancy
from vacancies.services.trends import period_windows


class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("api@example.test", "Tests-password!287")
        cls.other = User.objects.create_user("other-api@example.test", "Other-password!287", is_staff=True)
        cls.direction = Direction.objects.create(slug="java", name="Java")
        previous, current, _ = period_windows("week")
        for i in range(1, 16):
            vacancy = Vacancy.objects.create(
                external_id=str(i), title=f"Java разработчик {i}",
                company="Сбер" if i <= 3 else "Другая компания", hh_employer_id="3529" if i <= 3 else "",
                city="Москва", grade="middle", skills=["java"] if i != 3 else ["javascript"],
                published_at=previous if i == 1 else current, url=f"https://hh.ru/vacancy/{i}",
            )
            vacancy.directions.add(cls.direction)

    def setUp(self):
        self.client.force_login(self.user)
        self.date = (timezone.localdate() + timedelta(days=2)).isoformat()

    def create_data(self, **overrides):
        return {"vacancy": "1", "scheduled_for": self.date, "note": "Подготовить резюме", **overrides}

    def write(self, method, url, data, **extra):
        if method == "get":
            return self.client.get(url, **extra)
        return getattr(self.client, method)(url, data=json.dumps(data), content_type="application/json", **extra)

    def create_plan(self, user=None, vacancy="1", **overrides):
        return Application.objects.create(user=user or self.user, vacancy_id=vacancy,
                                          scheduled_for=self.date, **overrides)

    def test_reads_require_session_and_never_redirect_to_html_login(self):
        client = Client()
        for url in ("/api/v1/", "/api/v1/vacancies/", "/api/v1/vacancies/1/", "/api/v1/companies/",
                    "/api/v1/directions/", "/api/v1/vacancies/trend/", "/api/v1/applications/",
                    "/api/v1/applications/1/"):
            with self.subTest(url=url):
                response = client.get(url)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json()["error"]["code"], "not_authenticated")
                self.assertIn("WWW-Authenticate", response)
                self.assertEqual(response["Cache-Control"], "no-store")

    def test_session_login_csrf_rotation_logout_and_bad_credentials(self):
        client = Client(enforce_csrf_checks=True)
        token = client.get("/api/v1/session/").json()["csrf_token"]
        data = {"email": "API@EXAMPLE.TEST", "password": "Tests-password!287"}
        self.assertEqual(client.post("/api/v1/session/", data, content_type="application/json").status_code, 403)
        bad = client.post("/api/v1/session/", {**data, "password": "bad"},
                          content_type="application/json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(bad.status_code, 401)
        response = client.post("/api/v1/session/", data, content_type="application/json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["user"]["email"], self.user.email)
        self.assertNotIn("password", response.json()["user"])
        self.assertEqual(client.delete("/api/v1/session/", HTTP_X_CSRFTOKEN=token).status_code, 403)
        new_token = response.json()["csrf_token"]
        self.assertEqual(client.delete("/api/v1/session/", HTTP_X_CSRFTOKEN=new_token).status_code, 204)
        self.assertEqual(client.get("/api/v1/vacancies/").status_code, 401)

    def test_list_filters_exact_skill_pagination_and_bounded_queries(self):
        url = "/api/v1/vacancies/"
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url, {"company": "sber", "skill": "java", "direction": "java", "page_size": 1})
        self.assertLessEqual(len(queries), 8)
        data = response.json()
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["results"][0]["id"], "2")
        self.assertEqual(data["results"][0]["directions"], [{"slug": "java", "name": "Java"}])
        self.assertIn("company=sber", data["next"])
        self.assertIn("skill=java", data["next"])
        second = self.client.get(data["next"]).json()
        self.assertEqual(second["results"][0]["id"], "1")
        self.assertIsNone(second["next"])
        self.assertTrue(second["previous"])
        self.assertEqual(self.client.get(url, {"company": "tbank"}).json()["results"], [])
        plan = self.create_plan()
        available = self.client.get(url, {"available": "true"}).json()
        self.assertEqual(available["count"], 14)
        plan.cancel()
        self.assertEqual(self.client.get(url, {"available": "true"}).json()["count"], 15)

    def test_invalid_queries_status_codes_and_content_negotiation(self):
        for params in ({"page": 0}, {"page": "bad"}, {"page_size": 101}, {"page_size": -1},
                       {"company": "unknown"}, {"period": "forever"}, {"date_from": "wrong"},
                       {"date_from": "2030-01-02", "date_to": "2020-01-01"}, {"unknown": "x"}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get("/api/v1/vacancies/", params).status_code, 400)
        self.assertEqual(self.client.get("/api/v1/vacancies/?company=sber&company=tbank").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/vacancies/?page=99").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/vacancies/", HTTP_ACCEPT="application/xml").status_code, 406)
        self.assertEqual(self.client.get("/api/v1/vacancies/missing/").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/missing/").json()["error"]["code"], "not_found")
        for method in ("post", "put", "patch", "delete"):
            response = self.write(method, "/api/v1/vacancies/1/", {"title": "Changed"})
            self.assertEqual(response.status_code, 405)
            self.assertIn("GET", response["Allow"])
        self.assertEqual(self.client.head("/api/v1/vacancies/").content, b"")
        self.assertIn("GET", self.client.options("/api/v1/vacancies/").json()["methods"])

    def test_trend_and_catalogues_share_existing_data(self):
        data = self.client.get("/api/v1/vacancies/trend/", {"company": "sber", "skill": "java"}).json()
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["trend"]["current"], 1)
        self.assertEqual(data["trend"]["previous"], 1)
        self.assertEqual(data["trend"]["percentage"], 0)
        empty = self.client.get("/api/v1/vacancies/trend/?company=tbank").json()
        self.assertIsNone(empty["trend"]["percentage"])
        self.assertEqual(self.client.get("/api/v1/directions/").json()["results"],
                         [{"slug": "java", "name": "Java", "vacancy_count": 15}])
        companies = {item["key"]: item for item in self.client.get("/api/v1/companies/").json()["results"]}
        self.assertEqual(len(companies), 2)
        self.assertEqual(companies["sber"]["vacancy_count"], 3)

    def test_create_get_put_patch_delete_plan_without_touching_vacancy(self):
        created = self.write("post", "/api/v1/applications/", self.create_data())
        self.assertEqual(created.status_code, 201)
        url = created["Location"]
        item = Application.objects.get()
        self.assertEqual(item.user, self.user)
        self.assertEqual(created.json()["status"], "active")
        self.assertEqual(self.client.get(url).json()["id"], item.pk)
        updated = self.write("put", url, {"vacancy": "2", "scheduled_for": self.date})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["note"], "")
        self.assertEqual(updated.json()["vacancy"], "2")
        patched = self.write("patch", url, {"note": "Только заметка"})
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["note"], "Только заметка")
        self.assertEqual(patched.json()["vacancy"], "2")
        self.assertEqual(patched.json()["scheduled_for"], self.date)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertFalse(Application.objects.exists())
        self.assertTrue(Vacancy.objects.filter(pk="2").exists())

    def test_form_encoding_and_input_validation_no_mass_assignment(self):
        url = "/api/v1/applications/"
        for data in (self.create_data(user=str(self.other.pk)), self.create_data(status="completed"),
                     self.create_data(scheduled_for="2000-01-01"), self.create_data(vacancy="missing"),
                     self.create_data(note="x" * 3001), self.create_data(vacancy=True),
                     self.create_data(note=None), {}, []):
            with self.subTest(data=str(data)[:80]):
                self.assertEqual(self.write("post", url, data).status_code, 400)
        for payload in ('{"vacancy":', '{"note":"one","note":"two"}', b'\xff'):
            self.assertEqual(self.client.post(url, payload, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(url, "x", content_type="text/plain").status_code, 415)
        self.assertEqual(self.write("post", url, self.create_data(note="x" * 17000)).status_code, 413)
        self.assertFalse(Application.objects.exists())
        form_response = self.client.post(url, urlencode(self.create_data()), content_type="application/x-www-form-urlencoded")
        self.assertEqual(form_response.status_code, 201)
        updated = self.client.put(form_response["Location"], urlencode(self.create_data(note="Форма PUT")),
                                  content_type="application/x-www-form-urlencoded")
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["note"], "Форма PUT")

    def test_plan_privacy_for_all_operations_including_staff(self):
        plan = self.create_plan(note="PRIVATE NOTE")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get("/api/v1/applications/").json()["count"], 0)
        url = reverse("api:application-detail", args=[plan.pk])
        for method in ("get", "put", "patch", "delete"):
            response = self.write(method, url, self.create_data())
            self.assertEqual(response.status_code, 404)
            self.assertNotContains(response, "PRIVATE NOTE", status_code=404)
        for action in ("cancel", "complete"):
            self.assertEqual(self.client.post(f"{url}{action}/").status_code, 404)
        plan.refresh_from_db()
        self.assertEqual(plan.status, "active")

    def test_transitions_conflicts_and_duplicate_constraint(self):
        plan = self.create_plan()
        url = reverse("api:application-detail", args=[plan.pk])
        self.assertEqual(self.write("post", "/api/v1/applications/", self.create_data()).status_code, 400)
        for _ in range(2):
            self.assertEqual(self.client.post(f"{url}cancel/").json()["status"], "cancelled")
        self.assertEqual(self.client.post(f"{url}complete/").json()["status"], "cancelled")
        self.assertEqual(self.write("patch", url, {"note": "Late"}).status_code, 409)
        self.assertTrue(Application.objects.filter(pk=plan.pk).exists())
        self.assertEqual(self.write("post", "/api/v1/applications/", self.create_data()).status_code, 201)
        self.assertEqual(Application.objects.count(), 2)
        with patch("api.views.save_application_form", side_effect=IntegrityError("private conflict")):
            response = self.write("post", "/api/v1/applications/", self.create_data(vacancy="3"))
        self.assertEqual(response.status_code, 409)
        self.assertNotContains(response, "private conflict", status_code=409)

    def test_unsafe_operations_require_csrf_and_return_json_errors(self):
        plan = self.create_plan()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        url = reverse("api:application-detail", args=[plan.pk])
        for method, path in (("post", "/api/v1/applications/"), ("put", url), ("patch", url),
                             ("delete", url), ("post", f"{url}cancel/"), ("post", f"{url}complete/")):
            response = getattr(client, method)(path, self.create_data(), content_type="application/json")
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["error"]["code"], "csrf_failed")
        token = client.get("/api/v1/session/").json()["csrf_token"]
        response = client.patch(url, {"note": "CSRF OK"}, content_type="application/json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.delete(url, HTTP_X_CSRFTOKEN=token).status_code, 204)

    def test_list_plan_filters_and_internal_errors_do_not_leak_details(self):
        own = self.create_plan(note="Наш поиск")
        self.create_plan(self.other, vacancy="2", note="OTHER PRIVATE")
        result = self.client.get("/api/v1/applications/", {"q": "Наш", "status": "active", "date": self.date}).json()
        self.assertEqual([x["id"] for x in result["results"]], [own.pk])
        with patch("api.views.save_application_form", side_effect=DatabaseError("PRIVATE_DATABASE_PASSWORD")):
            with self.assertLogs("api.http", level="ERROR"):
                response = self.write("post", "/api/v1/applications/", self.create_data(vacancy="3"))
        self.assertEqual(response.status_code, 500)
        self.assertNotContains(response, "PRIVATE_DATABASE_PASSWORD", status_code=500)

    def test_documentation_schema_and_named_routes(self):
        self.assertContains(self.client.get(reverse("api:docs")), "REST API")
        self.assertContains(self.client.get("/"), reverse("api:docs"))
        schema = Client().get(reverse("api:schema")).json()
        self.assertEqual(schema["openapi"], "3.1.0")
        self.assertIn("/api/v1/applications/{id}/", schema["paths"])
        for path, methods in schema["paths"].items():
            resolved = resolve(path.replace("{id}", "1"))
            for method in methods:
                if method != "parameters":
                    self.assertIn(method.upper(), resolved.func.api_methods)
        self.assertEqual(self.client.get("/api/v1/").json()["resources"]["vacancies"], "/api/v1/vacancies/")


class HealthTests(TestCase):
    def test_health_is_public_uncached_and_does_not_expose_database_details(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertEqual(response["Cache-Control"], "no-store")
        with patch("core.views.connection.cursor", side_effect=DatabaseError("PRIVATE CONNECTION STRING")):
            response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})

    def test_https_is_required_except_for_local_health_probe(self):
        with self.settings(SECURE_SSL_REDIRECT=True, SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https")):
            self.assertEqual(self.client.get("/api/v1/session/").status_code, 301)
            self.assertEqual(self.client.get("/api/v1/session/", HTTP_X_FORWARDED_PROTO="https").status_code, 200)
            self.assertEqual(self.client.get("/health/").status_code, 200)
        with self.settings(SECURE_SSL_REDIRECT=True, SECURE_PROXY_SSL_HEADER=None):
            self.assertEqual(self.client.get("/api/v1/session/", HTTP_X_FORWARDED_PROTO="https").status_code, 301)
