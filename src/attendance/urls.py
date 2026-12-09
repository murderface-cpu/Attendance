from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .api.views_agent import HeartbeatView, JobClaimView, JobCompleteView, PunchBatchView
from .api.views_host import (
    DailyRecordViewSet, DeviceUserViewSet, DeviceViewSet, PersonViewSet, PunchViewSet, ShiftAssignmentViewSet,
    ShiftViewSet,
)
from .api.views_meta import WhoAmIView
from .api.views_reports import ReportSummaryView

app_name = "attendance"

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("people", PersonViewSet, basename="person")
router.register("devices", DeviceViewSet, basename="device")
router.register("device-users", DeviceUserViewSet, basename="device-user")
router.register("punches", PunchViewSet, basename="punch")
router.register("shifts", ShiftViewSet, basename="shift")
router.register("shift-assignments", ShiftAssignmentViewSet, basename="shift-assignment")
router.register("daily-records", DailyRecordViewSet, basename="daily-record")

urlpatterns = [
    path("me/", WhoAmIView.as_view(), name="me"),
    # Agent endpoints. Listed before the router so "batch" is never read as a punch id.
    path("punches/batch/", PunchBatchView.as_view(), name="punch-batch"),
    path("agent/heartbeat/", HeartbeatView.as_view(), name="agent-heartbeat"),
    path("agent/jobs/claim/", JobClaimView.as_view(), name="agent-job-claim"),
    path("agent/jobs/<uuid:pk>/complete/", JobCompleteView.as_view(), name="agent-job-complete"),
    path("reports/summary/", ReportSummaryView.as_view(), name="report-summary"),
    path("", include(router.urls)),
]
