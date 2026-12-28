import hashlib
import secrets

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import BasePermission

from api.models import AuthToken, Sensor


def generate_secret():
    return secrets.token_urlsafe(32)


def hash_secret(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


class BearerAuthentication(BaseAuthentication):
    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != b"bearer":
            return None
        if len(parts) != 2:
            raise AuthenticationFailed("Niepoprawny nagłówek Authorization.")

        token = (
            AuthToken.objects.select_related("user")
            .filter(token_hash=hash_secret(parts[1].decode("latin-1")), expires_at__gt=timezone.now())
            .first()
        )
        if token is None or not token.user.is_active:
            raise AuthenticationFailed("Token jest niepoprawny lub wygasł.")
        return token.user, token

    def authenticate_header(self, request):
        return "Bearer"


class SensorAuthentication(BaseAuthentication):
    def authenticate(self, request):
        key = request.headers.get("X-API-Key")
        if not key:
            return None
        sensor = Sensor.objects.filter(key_hash=hash_secret(key)).first()
        if sensor is None:
            raise AuthenticationFailed("Klucz API czujnika jest niepoprawny.")
        return None, sensor

    def authenticate_header(self, request):
        return "ApiKey"


class IsSensor(BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, Sensor)
