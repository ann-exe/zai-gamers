from datetime import timedelta
from urllib.parse import urlencode

from django.utils import timezone

from api.models import Measurement, Series
from api.tests.base import ApiTestCase

T0, T1, T2 = "2026-01-10T10:00:00Z", "2026-01-10T11:00:00Z", "2026-01-10T12:00:00Z"


class SendMeasurementTests(ApiTestCase):
    def test_saves_measurement(self):
        response = self.send(21.5, T1)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.request("get", response["Location"]).json(), response.json())
        self.assertEqual(response.json()["seriesId"], self.series.pk)
        self.assertEqual(response.json()["timestamp"], T1)

    def test_missing_timestamp_uses_server_time(self):
        self.send(5)
        self.assertLess(timezone.now() - Measurement.objects.get().timestamp, timedelta(minutes=1))

    def test_range_is_inclusive(self):
        self.assertEqual([self.send(value).status_code for value in (0, 100)], [201, 201])

    def test_value_outside_range_is_rejected_and_logged(self):
        with self.assertLogs("api.views", "WARNING") as logs:
            self.assertProblem(self.send(100.1), 422)
        self.assertIn("100.1", logs.output[0])
        self.assertNotIn(self.api_key, logs.output[0])
        self.assertFalse(Measurement.objects.exists())

    def test_future_timestamp(self):
        now = timezone.now()
        self.assertEqual(self.send(1, (now + timedelta(minutes=4)).isoformat()).status_code, 201)
        with self.assertLogs("api.views", "WARNING"):
            self.assertProblem(self.send(1, (now + timedelta(minutes=6)).isoformat()), 422)

    def test_invalid_bodies(self):
        cases = [
            '{"value": "21.5"}', '{"value": true}', '{"value": null}', '{"value": NaN}', '{"value": 1e999}',
            "{}", "[]", '{"value":', '{"value": 1, "timestamp": "wczoraj"}',
            '{"value": 1, "timestamp": "2026-01-10T10:00:00"}', '{"value": 1, "timestamp": 5}',
            '{"value": 1, "timestamp": "0001-01-01T00:00:00+14:00"}',
        ]
        for body in cases:
            with self.subTest(body=body):
                self.assertProblem(self.request("post", "/api/measurements", body, key=self.api_key), 400)

    def test_requires_sensor_key(self):
        for credentials in [{}, {"key": "x" * 40}, {"token": self.token}]:
            with self.subTest(credentials=credentials):
                self.assertProblem(self.request("post", "/api/measurements", {"value": 1}, **credentials), 401)

    def test_unsupported_content_type(self):
        response = self.client.post(
            "/api/measurements", "value=1", content_type="text/plain", secure=True, headers={"X-API-Key": self.api_key}
        )
        self.assertProblem(response, 415)

    def test_measurements_are_immutable(self):
        location = self.send(7)["Location"]
        for method in ("put", "patch", "delete"):
            with self.subTest(method=method):
                self.assertProblem(self.request(method, location, {"value": 8}, token=self.token), 405)
        self.assertEqual(self.request("get", location).json()["value"], 7)

    def test_last_measurement_time_keeps_the_latest(self):
        self.send(1, T2)
        self.send(1, T0)
        sensor = self.request("get", f"/api/sensors/{self.sensor.pk}", token=self.token).json()
        self.assertEqual(sensor["lastMeasurementAt"], T2)


class ListMeasurementsTests(ApiTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.other = Series.objects.create(name="Other", min_value=0, max_value=100, color="#ff7f0e")
        for series, value, timestamp in [(cls.series, 1, T1), (cls.series, 2, T0), (cls.series, 3, T2), (cls.other, 4, T1)]:
            Measurement.objects.create(series=series, value=value, timestamp=timestamp)

    def values(self, **params):
        response = self.request("get", f"/api/measurements?{urlencode(params)}")
        self.assertEqual(response.status_code, 200, response.content)
        return [item["value"] for item in response.json()]

    def test_filters_and_sorting(self):
        series = self.series.pk
        self.assertEqual(self.values(), [2, 1, 4, 3])
        self.assertEqual(self.values(series=series), [2, 1, 3])
        self.assertEqual(self.values(series=f"{series},{self.other.pk}"), [2, 1, 4, 3])
        self.assertEqual(self.values(series=999999), [])
        self.assertEqual(self.values(series=series, sort="-timestamp"), [3, 1, 2])
        self.assertEqual(self.values(series=series, limit=1), [2])

    def test_time_range_is_inclusive(self):
        self.assertEqual(self.values(series=self.series.pk, **{"from": T0, "to": T1}), [2, 1])

    def test_time_zone_offset(self):
        self.assertEqual(self.values(**{"from": "2026-01-10T13:00:00+01:00"}), [3])

    def test_invalid_parameters(self):
        for query in ["from=nie-data", "to=2026-01-10", "series=abc", "series=1,,2", "sort=value", "limit=0", "limit=10001", "limit=x"]:
            with self.subTest(query=query):
                self.assertProblem(self.request("get", f"/api/measurements?{query}"), 400)
