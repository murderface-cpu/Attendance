from django.urls import path

from .api.views_meta import WhoAmIView

app_name = "attendance"

urlpatterns = [
    path("me/", WhoAmIView.as_view(), name="me"),
]
