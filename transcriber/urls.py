from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("upload/", views.upload_video, name="upload_video"),
    path("run/", views.run_processing, name="run_processing"),
    path("status/<str:job_id>/", views.job_status, name="job_status"),
    path("settings/", views.settings_view, name="settings"),
]
