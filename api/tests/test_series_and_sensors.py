from django.db import IntegrityError, transaction

from api.models import Measurement, Sensor, Series
from api.tests.base import ApiTestCase

VALID = {"name": "Bongo Cat", "minValue": 0, "maxValue": 500000, "color": "#ff7f0e"}


class SeriesTests(ApiTestCase):
    def url(self, pk=None):
        return f"/api/series/{pk or self.series.pk}"

    def test_reading_is_public(self):
        self.assertEqual(len(self.request("get", "/api/series").json()), 1)
        self.assertEqual(self.request("get", self.url()).json()["name"], "Deadlock")

    def test_create(self):
        response = self.request("post", "/api/series", {**VALID, "icon": "square", "unit": "graczy"}, token=self.token)
        self.assertEqual(response.status_code, 201)
        created = self.request("get", response["Location"]).json()
        self.assertEqual(created, response.json())
        self.assertEqual((created["icon"], created["unit"]), ("square", "graczy"))

    def test_put_replaces_all_fields(self):
        Series.objects.filter(pk=self.series.pk).update(icon="circle", unit="graczy")
        response = self.request("put", self.url(), VALID, token=self.token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"id": self.series.pk, "icon": None, "unit": None, **VALID})

    def test_put_rejects_range_excluding_saved_values(self):
        self.send(50)
        response = self.request("put", self.url(), {**VALID, "maxValue": 49}, token=self.token)
        self.assertProblem(response, 409)
        self.assertEqual(self.request("get", self.url()).json()["maxValue"], 100)
        self.assertEqual(self.request("put", self.url(), {**VALID, "maxValue": 50}, token=self.token).status_code, 200)

    def test_invalid_data(self):
        cases = [
            ({"minValue": 5, "maxValue": 5}, 422),
            ({"minValue": 6, "maxValue": 5}, 422),
            ({"name": ""}, 400),
            ({"name": "x" * 101}, 400),
            ({"name": 5}, 400),
            ({"minValue": "0"}, 400),
            ({"minValue": True}, 400),
            ({"color": "red"}, 400),
            ({"color": "#ff7f0g"}, 400),
            ({"unit": "x" * 21}, 400),
        ]
        for change, status in cases:
            with self.subTest(change=change):
                self.assertProblem(self.request("post", "/api/series", {**VALID, **change}, token=self.token), status)
        self.assertEqual(Series.objects.count(), 1)

    def test_delete_removes_sensors_and_measurements(self):
        self.send(1)
        self.assertEqual(self.request("delete", self.url(), token=self.token).status_code, 204)
        self.assertEqual((Sensor.objects.count(), Measurement.objects.count()), (0, 0))
        self.assertProblem(self.request("get", self.url()), 404)
        self.assertProblem(self.send(1), 401)

    def test_writing_requires_admin_token(self):
        for method, path in [("post", "/api/series"), ("put", self.url()), ("delete", self.url())]:
            for credentials in [{}, {"token": "forged"}, {"key": self.api_key}]:
                with self.subTest(method=method, credentials=credentials):
                    self.assertProblem(self.request(method, path, VALID, **credentials), 401)

    def test_unknown_resources_return_404(self):
        for path in [self.url(999999999), self.url(10**30), "/api/series/abc", "/api/unknown"]:
            with self.subTest(path=path):
                self.assertProblem(self.request("get", path), 404)

    def test_database_enforces_range_order(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Series.objects.create(name="Bad", min_value=2, max_value=1, color="#000000")


class SensorTests(ApiTestCase):
    def test_register_returns_key_once(self):
        body = {"name": "New probe", "seriesId": self.series.pk}
        response = self.request("post", "/api/sensors", body, token=self.token)
        self.assertEqual(response.status_code, 201)
        key = response.json()["apiKey"]
        self.assertGreaterEqual(len(key), 32)
        self.assertFalse(Sensor.objects.filter(key_hash=key).exists())
        self.assertEqual(self.send(1, key=key).status_code, 201)
        for path in ["/api/sensors", response["Location"]]:
            content = self.request("get", path, token=self.token).content.decode()
            self.assertIn("New probe", content)
            self.assertNotIn(key, content)
            self.assertNotIn("hash", content.lower())

    def test_series_id_validation(self):
        cases = [(str(self.series.pk), 201), (999999999, 422), ("abc", 422), (True, 400), (None, 400)]
        for series_id, status in cases:
            with self.subTest(series_id=series_id):
                response = self.request("post", "/api/sensors", {"name": "x", "seriesId": series_id}, token=self.token)
                self.assertEqual(response.status_code, status)

    def test_unregistering_keeps_measurements(self):
        location = self.send(7)["Location"]
        path = f"/api/sensors/{self.sensor.pk}"
        self.assertEqual(self.request("delete", path, token=self.token).status_code, 204)
        self.assertProblem(self.send(8), 401)
        self.assertProblem(self.request("get", path, token=self.token), 404)
        measurement = self.request("get", location).json()
        self.assertEqual((measurement["value"], measurement["sensorId"]), (7, None))

    def test_all_operations_require_admin(self):
        path = f"/api/sensors/{self.sensor.pk}"
        for method, url in [("get", "/api/sensors"), ("post", "/api/sensors"), ("get", path), ("delete", path)]:
            with self.subTest(method=method, url=url):
                self.assertProblem(self.request(method, url), 401)
