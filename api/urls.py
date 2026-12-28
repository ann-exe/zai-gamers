from django.urls import path

from api import views

urlpatterns = [
    path("health", views.HealthView.as_view()),
]
