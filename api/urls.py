from django.urls import path, re_path

from api import views

urlpatterns = [
    path("health", views.HealthView.as_view()),
    path("auth/login", views.LoginView.as_view()),
    path("auth/logout", views.LogoutView.as_view()),
    path("auth/password", views.PasswordView.as_view()),
    path("series", views.SeriesListView.as_view()),
    path("series/<int:pk>", views.SeriesDetailView.as_view()),
    path("sensors", views.SensorListView.as_view()),
    path("sensors/<int:pk>", views.SensorDetailView.as_view()),
    path("measurements", views.MeasurementListView.as_view()),
    path("measurements/<int:pk>", views.MeasurementDetailView.as_view()),
    re_path(r"", views.NotFoundView.as_view()),
]
