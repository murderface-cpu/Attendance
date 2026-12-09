from django.urls import include, path

urlpatterns = [path("attendance/", include("attendance.urls"))]
