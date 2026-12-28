from django.conf import settings
from django.db import models


class AuthToken(models.Model):
    token_hash = models.CharField(unique=True, max_length=64)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="auth_tokens")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()


class Series(models.Model):
    name = models.CharField(max_length=100)
    min_value = models.FloatField()
    max_value = models.FloatField()
    color = models.CharField(max_length=7)
    icon = models.CharField(max_length=50, null=True, blank=True)
    unit = models.CharField(max_length=20, null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(min_value__lt=models.F("max_value")),
                name="series_min_lt_max",
            )
        ]


class Sensor(models.Model):
    name = models.CharField(max_length=100)
    key_hash = models.CharField(unique=True, max_length=64)
    series = models.ForeignKey(Series, on_delete=models.CASCADE, related_name="sensors")
    created_at = models.DateTimeField(auto_now_add=True)
    last_measurement_at = models.DateTimeField(null=True, blank=True)


class Measurement(models.Model):
    series = models.ForeignKey(Series, on_delete=models.CASCADE, related_name="measurements", db_index=False)
    sensor = models.ForeignKey(Sensor, on_delete=models.SET_NULL, null=True, blank=True, related_name="measurements")
    value = models.FloatField()
    timestamp = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(fields=["series", "timestamp"]),
            models.Index(fields=["timestamp"]),
        ]
