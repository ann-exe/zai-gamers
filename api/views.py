import logging
from datetime import timedelta

from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from api.authentication import (
    BearerAuthentication,
    IsSensor,
    SensorAuthentication,
    generate_secret,
    hash_secret,
)
from api.exceptions import Conflict, UnprocessableEntity
from api.models import AuthToken, Measurement, Sensor, Series
from api.serializers import (
    LoginSerializer,
    MeasurementSerializer,
    PasswordChangeSerializer,
    SensorSerializer,
    SeriesSerializer,
    parse_id,
    parse_timestamp,
)

logger = logging.getLogger(__name__)

TOKEN_LIFETIME = timedelta(hours=8)
MAX_CLOCK_SKEW = timedelta(minutes=5)
DEFAULT_LIMIT = 1000
MAX_LIMIT = 10000
NO_STORE = {"Cache-Control": "no-store"}


def validated(serializer):
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def reject_measurement(sensor, field, reason):
    logger.warning("Odrzucono wynik: seria=%s czujnik=%s. %s", sensor.series_id, sensor.pk, reason)
    raise UnprocessableEntity(reason, field=field)


def parse_series_ids(raw):
    ids = [parse_id(part.strip()) for part in raw.split(",")]
    if None in ids:
        raise ValidationError({"series": "Wymagana lista identyfikatorów rozdzielonych przecinkami."})
    return ids


def parse_time(params, name):
    parsed = parse_timestamp(params[name])
    if parsed is None:
        raise ValidationError({name: "Wymagana data ISO 8601 ze strefą czasową, np. 2026-10-15T08:30:00Z."})
    return parsed


class PublicView(APIView):
    permission_classes = [AllowAny]


class AdminView(APIView):
    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAdminUser]


class PublicReadAdminWriteView(AdminView):
    def is_public(self):
        return self.request.method in ("GET", "HEAD", "OPTIONS")

    def get_authenticators(self):
        return [] if self.is_public() else super().get_authenticators()

    def get_permissions(self):
        return [AllowAny()] if self.is_public() else super().get_permissions()


class HealthView(PublicView):
    def get(self, request):
        return Response({"status": "ok"})


class NotFoundView(PublicView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        raise NotFound("Podana ścieżka nie istnieje.")


class LoginView(PublicView):
    def get_authenticate_header(self, request):
        return "Bearer"

    def post(self, request):
        data = validated(LoginSerializer(data=request.data))
        user = authenticate(request, username=data["username"], password=data["password"])
        if user is None or not user.is_staff:
            raise AuthenticationFailed("Niepoprawna nazwa użytkownika lub hasło.")

        now = timezone.now()
        AuthToken.objects.filter(expires_at__lte=now).delete()
        token = generate_secret()
        AuthToken.objects.create(user=user, token_hash=hash_secret(token), expires_at=now + TOKEN_LIFETIME)
        return Response(
            {
                "accessToken": token,
                "tokenType": "Bearer",
                "expiresIn": int(TOKEN_LIFETIME.total_seconds()),
            },
            headers=NO_STORE,
        )


class LogoutView(AdminView):
    def post(self, request):
        request.auth.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordView(AdminView):
    def put(self, request):
        data = validated(PasswordChangeSerializer(data=request.data))
        user = request.user
        if not user.check_password(data["currentPassword"]):
            raise PermissionDenied("Aktualne hasło jest niepoprawne.")
        try:
            validate_password(data["newPassword"], user)
        except DjangoValidationError as error:
            raise UnprocessableEntity(" ".join(error.messages), field="newPassword") from error

        with transaction.atomic():
            user.set_password(data["newPassword"])
            user.save(update_fields=["password"])
            user.auth_tokens.exclude(pk=request.auth.pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SeriesListView(PublicReadAdminWriteView):
    def get(self, request):
        return Response(SeriesSerializer(Series.objects.order_by("id"), many=True).data)

    def post(self, request):
        serializer = SeriesSerializer(data=request.data)
        validated(serializer)
        series = serializer.save()
        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED,
            headers={"Location": f"/api/series/{series.pk}"},
        )


class SeriesDetailView(PublicReadAdminWriteView):
    def get(self, request, pk):
        return Response(SeriesSerializer(get_object_or_404(Series, pk=pk)).data)

    @transaction.atomic
    def put(self, request, pk):
        series = get_object_or_404(Series.objects.select_for_update(), pk=pk)
        serializer = SeriesSerializer(series, data=request.data)
        data = validated(serializer)
        outside_range = Q(value__lt=data["min_value"]) | Q(value__gt=data["max_value"])
        if series.measurements.filter(outside_range).exists():
            raise Conflict("W serii znajdują się już wyniki spoza podanego przedziału.")
        serializer.save()
        return Response(serializer.data)

    @transaction.atomic
    def delete(self, request, pk):
        get_object_or_404(Series.objects.select_for_update(), pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SensorListView(AdminView):
    def get(self, request):
        return Response(SensorSerializer(Sensor.objects.order_by("id"), many=True).data)

    @transaction.atomic
    def post(self, request):
        data = validated(SensorSerializer(data=request.data))
        series = Series.objects.select_for_update().filter(pk=data["series_id"]).first()
        if series is None:
            raise UnprocessableEntity("Wskazana seria nie istnieje.", field="seriesId")

        api_key = generate_secret()
        sensor = Sensor.objects.create(name=data["name"], series=series, key_hash=hash_secret(api_key))
        return Response(
            {**SensorSerializer(sensor).data, "apiKey": api_key},
            status=status.HTTP_201_CREATED,
            headers={"Location": f"/api/sensors/{sensor.pk}", **NO_STORE},
        )


class SensorDetailView(AdminView):
    def get(self, request, pk):
        return Response(SensorSerializer(get_object_or_404(Sensor, pk=pk)).data)

    @transaction.atomic
    def delete(self, request, pk):
        get_object_or_404(Sensor.objects.select_for_update(), pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeasurementListView(APIView):
    def get_authenticators(self):
        return [SensorAuthentication()] if self.request.method == "POST" else []

    def get_permissions(self):
        return [IsSensor()] if self.request.method == "POST" else [AllowAny()]

    def get(self, request):
        params = request.query_params
        measurements = Measurement.objects.all()
        if params.get("series"):
            measurements = measurements.filter(series_id__in=parse_series_ids(params["series"]))
        if "from" in params:
            measurements = measurements.filter(timestamp__gte=parse_time(params, "from"))
        if "to" in params:
            measurements = measurements.filter(timestamp__lte=parse_time(params, "to"))

        sort = params.get("sort", "timestamp")
        if sort not in ("timestamp", "-timestamp"):
            raise ValidationError({"sort": "Dozwolone wartości: timestamp, -timestamp."})
        order = ("-timestamp", "-id") if sort == "-timestamp" else ("timestamp", "id")

        limit = parse_id(params.get("limit", str(DEFAULT_LIMIT)))
        if limit is None or limit > MAX_LIMIT:
            raise ValidationError({"limit": f"Wymagana liczba całkowita od 1 do {MAX_LIMIT}."})
        return Response(MeasurementSerializer(measurements.order_by(*order)[:limit], many=True).data)

    @transaction.atomic
    def post(self, request):
        data = validated(MeasurementSerializer(data=request.data))
        series = Series.objects.select_for_update().filter(pk=request.auth.series_id).first()
        sensor = Sensor.objects.select_for_update().filter(pk=request.auth.pk).first()
        if series is None or sensor is None:
            raise AuthenticationFailed("Czujnik został wyrejestrowany.")

        now = timezone.now()
        value = data["value"]
        timestamp = data.get("timestamp", now)
        if not series.min_value <= value <= series.max_value:
            reject_measurement(sensor, "value", f"Wartość {value} jest spoza przedziału [{series.min_value}, {series.max_value}].")
        if timestamp > now + MAX_CLOCK_SKEW:
            reject_measurement(sensor, "timestamp", f"Znacznik czasu {timestamp.isoformat()} jest z przyszłości.")

        measurement = Measurement.objects.create(series=series, sensor=sensor, value=value, timestamp=timestamp)
        if sensor.last_measurement_at is None or timestamp > sensor.last_measurement_at:
            sensor.last_measurement_at = timestamp
            sensor.save(update_fields=["last_measurement_at"])
        return Response(
            MeasurementSerializer(measurement).data,
            status=status.HTTP_201_CREATED,
            headers={"Location": f"/api/measurements/{measurement.pk}"},
        )


class MeasurementDetailView(PublicView):
    def get(self, request, pk):
        return Response(MeasurementSerializer(get_object_or_404(Measurement, pk=pk)).data)
