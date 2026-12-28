from django.urls import include, path

urlpatterns = [
    path("api/", include("api.urls")),
]

handler500 = "api.exceptions.server_error"
