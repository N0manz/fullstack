from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

User = get_user_model()


class AccountFlowTests(TestCase):
    def test_registration_login_and_post_only_logout(self):
        response = self.client.post(reverse("register"), {
            "first_name": "Анна", "email": "Anna@Example.COM",
            "password1": "market-observer!728", "password2": "market-observer!728",
        })
        self.assertRedirects(response, reverse("registration-done"))
        user = User.objects.get()
        self.assertEqual(user.email, "anna@example.com")
        self.assertTrue(user.check_password("market-observer!728"))
        self.assertFalse(user.is_staff)
        self.assertNotEqual(user.password, "market-observer!728")
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.client.post(reverse("logout"))
        self.assertNotIn("_auth_user_id", self.client.session)
        response = self.client.post(reverse("login"), {
            "username": "ANNA@EXAMPLE.COM", "password": "market-observer!728",
        })
        self.assertRedirects(response, reverse("vacancy-list"))

    def test_duplicate_email_is_rejected_case_insensitively(self):
        User.objects.create_user("anna@example.com", "market-observer!728")
        response = self.client.post(reverse("register"), {
            "first_name": "Анна", "email": "ANNA@example.com",
            "password1": "market-observer!728", "password2": "market-observer!728",
        })
        self.assertContains(response, "Этот email уже зарегистрирован")
        self.assertEqual(User.objects.count(), 1)

    def test_csrf_protection_and_external_redirect(self):
        user = User.objects.create_user("anna@example.com", "market-observer!728")
        csrf_client = Client(enforce_csrf_checks=True)
        self.assertEqual(csrf_client.post(reverse("login"), {}).status_code, 403)
        response = self.client.post(reverse("login"), {
            "username": user.email, "password": "market-observer!728", "next": "https://evil.example/",
        })
        self.assertRedirects(response, reverse("vacancy-list"))

    def test_custom_email_user_works_in_django_admin(self):
        admin = User.objects.create_superuser("admin@example.com", "strong-pass!728")
        self.client.force_login(admin)
        self.assertEqual(self.client.get("/admin/accounts/user/").status_code, 200)
        self.assertEqual(self.client.get("/admin/accounts/user/add/").status_code, 200)
        response = self.client.post("/admin/accounts/user/add/", {
            "email": "new@example.com", "password1": "different-strong!728",
            "password2": "different-strong!728", "usable_password": "true",
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.get(email="new@example.com").check_password("different-strong!728"))
