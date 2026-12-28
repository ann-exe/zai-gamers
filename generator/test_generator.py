import contextlib
import io
import unittest
from datetime import UTC, datetime, timedelta
from unittest import mock

import requests

from generator import generator

NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)


def fake_response(status, body):
    response = requests.Response()
    response.status_code = status
    response.json = lambda: body
    return response


class GeneratorTests(unittest.TestCase):
    def test_values_stay_in_range(self):
        for hour in range(200):
            self.assertTrue(10 <= generator.sine_value(10, 20, NOW + timedelta(hours=hour)) <= 20)
            self.assertTrue(10 <= generator.random_value(10, 20) <= 20)

    def test_history_timestamps_end_at_given_time(self):
        expected = [NOW - timedelta(hours=2), NOW - timedelta(hours=1), NOW]
        self.assertEqual(generator.history_timestamps(3, 3600, NOW), expected)

    def test_steam_uses_ranking_then_fallback(self):
        ranking = fake_response(200, {"response": {"ranks": [{"appid": 440, "concurrent_in_game": 111}]}})
        single = fake_response(200, {"response": {"player_count": 7, "result": 1}})
        with mock.patch("requests.get", side_effect=[ranking]):
            self.assertEqual(generator.steam_value(440), 111)
        with mock.patch("requests.get", side_effect=[ranking, single]):
            self.assertEqual(generator.steam_value(570), 7)

    def test_steam_failure_sends_nothing(self):
        args = generator.parse_args(["live", "--source", "steam", "--app-id", "440", "--api-key", "k", "--count", "1"])
        with (
            mock.patch("requests.get", side_effect=requests.ConnectionError),
            mock.patch("requests.post") as post,
            contextlib.redirect_stderr(io.StringIO()),
        ):
            generator.run_live(args)
        post.assert_not_called()

    def test_error_responses(self):
        cases = [(422, generator.MeasurementRejected), (401, generator.GeneratorError), (500, generator.GeneratorError)]
        for status, error in cases:
            with self.subTest(status=status), mock.patch("requests.post", return_value=fake_response(status, {"detail": "Powód"})):
                with self.assertRaisesRegex(error, "Powód"):
                    generator.send_measurement("http://localhost", "k", 1, NOW)

    def test_connection_errors_are_retried(self):
        results = [requests.ConnectionError, fake_response(503, {}), fake_response(201, {})]
        with (
            mock.patch("requests.post", side_effect=results) as post,
            mock.patch("time.sleep"),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            generator.send_measurement("http://localhost", "k", 1, NOW)
        self.assertEqual(post.call_count, 3)

    def test_steam_options_are_validated(self):
        for options in (["history", "--app-id", "440"], ["live"], ["live", "--app-id", "440", "--interval", "10"]):
            with self.subTest(options=options), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                generator.parse_args([*options, "--source", "steam", "--api-key", "k"])
