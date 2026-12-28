from django.test import SimpleTestCase


class HealthTests(SimpleTestCase):
    def test_returns_ok(self):
        response = self.client.get("/api/health", secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_sends_security_headers(self):
        response = self.client.get("/api/health", secure=True)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'self'", response["Content-Security-Policy"])

    def test_unsupported_accept_returns_406(self):
        response = self.client.get("/api/health", secure=True, headers={"accept": "application/xml"})
        self.assertEqual(response.status_code, 406)
