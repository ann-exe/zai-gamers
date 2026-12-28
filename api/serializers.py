import math
from datetime import UTC

from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from api.exceptions import UnprocessableEntity
from api.models import Measurement, Sensor, Series


def parse_timestamp(value):
    try:
        parsed = parse_datetime(value)
        if parsed is None or parsed.tzinfo is None:
            return None
        return parsed.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def parse_id(value):
    try:
        number = int(value)
    except ValueError:
        return None
    return number if number > 0 else None


class StrictFloatField(serializers.FloatField):
    def to_internal_value(self, data):
        if isinstance(data, bool) or not isinstance(data, (int, float)):
            self.fail("invalid")
        try:
            number = float(data)
        except OverflowError:
            self.fail("invalid")
        if not math.isfinite(number):
            self.fail("invalid")
        return number


class StrictCharField(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class TimestampField(serializers.DateTimeField):
    default_error_messages = {
        "invalid": "Wymagana data ISO 8601 ze strefą czasową, np. 2026-10-15T08:30:00Z.",
    }

    def to_internal_value(self, value):
        parsed = parse_timestamp(value) if isinstance(value, str) else None
        if parsed is None:
            self.fail("invalid")
        return parsed


class IdField(serializers.Field):
    default_error_messages = {"invalid": "Identyfikator musi być liczbą całkowitą lub napisem."}

    def to_internal_value(self, data):
        if isinstance(data, bool) or not isinstance(data, (int, str)):
            self.fail("invalid")
        return parse_id(data)

    def to_representation(self, value):
        return value


class LoginSerializer(serializers.Serializer):
    username = StrictCharField(trim_whitespace=False)
    password = StrictCharField(trim_whitespace=False)


class PasswordChangeSerializer(serializers.Serializer):
    currentPassword = StrictCharField(trim_whitespace=False)
    newPassword = StrictCharField(trim_whitespace=False, allow_blank=True)


class SeriesSerializer(serializers.ModelSerializer):
    name = StrictCharField(max_length=100)
    minValue = StrictFloatField(source="min_value")
    maxValue = StrictFloatField(source="max_value")
    color = serializers.RegexField(
        r"^#[0-9A-Fa-f]{6}$",
        error_messages={"invalid": "Kolor musi mieć format #RRGGBB."},
    )
    icon = StrictCharField(max_length=50, allow_null=True, allow_blank=True, default=None)
    unit = StrictCharField(max_length=20, allow_null=True, allow_blank=True, default=None)

    class Meta:
        model = Series
        fields = ["id", "name", "minValue", "maxValue", "color", "icon", "unit"]

    def validate(self, attrs):
        if attrs["min_value"] >= attrs["max_value"]:
            raise UnprocessableEntity("minValue musi być mniejsze niż maxValue.", field="minValue")
        return attrs


class SensorSerializer(serializers.ModelSerializer):
    name = StrictCharField(max_length=100)
    seriesId = IdField(source="series_id")
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    lastMeasurementAt = serializers.DateTimeField(source="last_measurement_at", read_only=True)

    class Meta:
        model = Sensor
        fields = ["id", "name", "seriesId", "createdAt", "lastMeasurementAt"]


class MeasurementSerializer(serializers.ModelSerializer):
    seriesId = serializers.IntegerField(source="series_id", read_only=True)
    sensorId = serializers.IntegerField(source="sensor_id", read_only=True)
    value = StrictFloatField()
    timestamp = TimestampField(required=False)

    class Meta:
        model = Measurement
        fields = ["id", "seriesId", "sensorId", "value", "timestamp"]
