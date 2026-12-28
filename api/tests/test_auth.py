import os
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command

from api.models import AuthToken
from api.tests.base import PASSWORD, ApiTestCase


class AuthTests(ApiTestCase):
    def login(self, username="admin", password=PASSWORD):
        return self.request("post", "/api/auth/login", {"username": username, "password": password})

    def test_login_returns_working_token(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["tokenType"], "Bearer")
        self.assertEqual(response.json()["expiresIn"], 8 * 3600)
        token = response.json()["accessToken"]
        self.assertEqual(self.request("get", "/api/sensors", token=token).status_code, 200)

    def test_token_and_password_are_stored_hashed(self):
        token = self.login().json()["accessToken"]
        self.assertFalse(AuthToken.objects.filter(token_hash=token).exists())
        self.assertTrue(self.admin.password.startswith("argon2$argon2id$"))

    def test_login_rejects_bad_credentials(self):
        get_user_model().objects.create_user("reader", password=PASSWORD)
        for username, password in [("admin", "wrong"), ("nobody", PASSWORD), ("reader", PASSWORD)]:
            with self.subTest(username=username):
                self.assertProblem(self.login(username, password), 401)

    def test_login_requires_all_fields(self):
        self.assertProblem(self.request("post", "/api/auth/login", {"username": "admin"}), 400)

    def test_logout_revokes_only_the_current_token(self):
        other = self.login().json()["accessToken"]
        self.assertEqual(self.request("post", "/api/auth/logout", token=other).status_code, 204)
        self.assertProblem(self.request("get", "/api/sensors", token=other), 401)
        self.assertEqual(self.request("get", "/api/sensors", token=self.token).status_code, 200)

    def test_expired_token_is_rejected(self):
        token = self.create_token(self.admin, lifetime=timedelta(seconds=-1))
        self.assertProblem(self.request("get", "/api/sensors", token=token), 401)

    def test_password_change_revokes_other_sessions(self):
        other = self.create_token(self.admin)
        body = {"currentPassword": PASSWORD, "newPassword": "Bongo-cat-43"}
        self.assertEqual(self.request("put", "/api/auth/password", body, token=self.token).status_code, 204)
        self.assertProblem(self.login(), 401)
        self.assertEqual(self.login(password="Bongo-cat-43").status_code, 200)
        self.assertEqual(self.request("get", "/api/sensors", token=self.token).status_code, 200)
        self.assertProblem(self.request("get", "/api/sensors", token=other), 401)

    def test_password_change_errors(self):
        cases = [
            ({"currentPassword": "wrong", "newPassword": "Bongo-cat-43"}, self.token, 403),
            ({"currentPassword": PASSWORD, "newPassword": "short"}, self.token, 422),
            ({"currentPassword": PASSWORD}, self.token, 400),
            ({"currentPassword": PASSWORD, "newPassword": "Bongo-cat-43"}, None, 401),
        ]
        for body, token, status in cases:
            with self.subTest(status=status):
                self.assertProblem(self.request("put", "/api/auth/password", body, token=token), status)

    def test_create_admin_does_not_overwrite_password(self):
        with mock.patch.dict(os.environ, {"ADMIN_USERNAME": "boss", "ADMIN_PASSWORD": PASSWORD}):
            call_command("create_admin", stdout=StringIO())
        with mock.patch.dict(os.environ, {"ADMIN_USERNAME": "boss", "ADMIN_PASSWORD": "Bongo-cat-43"}):
            call_command("create_admin", stdout=StringIO())
        self.assertEqual(self.login("boss").status_code, 200)
