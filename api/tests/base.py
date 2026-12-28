from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from api.authentication import generate_secret, hash_secret
from api.models import AuthToken, Sensor, Series

PASSWORD = "Bongo-cat-42"


class ApiTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_user("admin", password=PASSWORD, is_staff=True)
        cls.token = cls.create_token(cls.admin)
        cls.series = Series.objects.create(name="Deadlock", min_value=0, max_value=100, color="#1f77b4")
        cls.api_key = generate_secret()
        cls.sensor = Sensor.objects.create(name="Probe", series=cls.series, key_hash=hash_secret(cls.api_key))

    @staticmethod
    def create_token(user, lifetime=timedelta(hours=1)):
        token = generate_secret()
        AuthToken.objects.create(user=user, token_hash=hash_secret(token), expires_at=timezone.now() + lifetime)
        return token

    def request(self, method, path, body=None, token=None, key=None, **headers):
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if key:
            headers["X-API-Key"] = key
        kwargs = {} if body is None else {"data": body, "content_type": "application/json"}
        return getattr(self.client, method)(path, secure=True, headers=headers, **kwargs)

    def send(self, value, timestamp=None, key=None):
        body = {"value": value} if timestamp is None else {"value": value, "timestamp": timestamp}
        return self.request("post", "/api/measurements", body, key=key or self.api_key)

    def assertProblem(self, response, status):
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(response["Content-Type"], "application/problem+json; charset=utf-8")
        self.assertEqual(response.json()["status"], status)
        self.assertTrue(response.json()["title"])
