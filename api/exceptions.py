from http import HTTPStatus

from django.http import JsonResponse
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler

PROBLEM_JSON = "application/problem+json; charset=utf-8"


class UnprocessableEntity(APIException):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_detail = "Dane mają poprawny format, ale są niezgodne z zasadami aplikacji."

    def __init__(self, detail=None, field=None):
        super().__init__(detail)
        self.errors = [{"field": field, "message": str(self.detail)}] if field else []


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Nie można wprowadzić zmiany, ponieważ koliduje z zapisanymi już danymi."


def flatten_errors(errors, field=""):
    if isinstance(errors, dict):
        return [item for name, value in errors.items() for item in flatten_errors(value, name)]
    if isinstance(errors, list):
        return [item for value in errors for item in flatten_errors(value, field)]
    return [{"field": field, "message": str(errors)}]


def build_problem(status_code, detail, instance, errors=None):
    problem = {
        "type": "about:blank",
        "title": HTTPStatus(status_code).phrase,
        "status": status_code,
        "detail": detail,
        "instance": instance,
    }
    if errors:
        problem["errors"] = errors
    return problem


def problem_details_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, ValidationError):
        detail = "Żądanie zawiera niepoprawne dane."
        errors = flatten_errors(exc.detail)
    else:
        detail = str(response.data.get("detail", ""))
        errors = getattr(exc, "errors", None)

    response.data = build_problem(response.status_code, detail, context["request"].path, errors)
    response.content_type = PROBLEM_JSON
    return response


def server_error(request):
    problem = build_problem(500, "Wystąpił nieoczekiwany błąd serwera.", request.path)
    return JsonResponse(problem, status=500, content_type=PROBLEM_JSON, json_dumps_params={"ensure_ascii": False})
