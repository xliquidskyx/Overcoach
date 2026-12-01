from django.urls import path

from . import views

app_name = "training"

urlpatterns = [
    path("today/", views.today, name="today"),
    path("onboarding/", views.onboarding, name="onboarding"),
    path("days/<int:pk>/", views.day_detail, name="day_detail"),
    path("sessions/start/", views.start_session_view, name="start_session"),
]
