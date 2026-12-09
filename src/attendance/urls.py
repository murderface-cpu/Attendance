from django.urls import path

from .api.views_agent import HeartbeatView, JobClaimView, JobCompleteView, PunchBatchView
from .api.views_meta import WhoAmIView

app_name = "attendance"

urlpatterns = [
    path("me/", WhoAmIView.as_view(), name="me"),
    # Agent endpoints. Listed before the router so "batch" is never read as a punch id.
    path("punches/batch/", PunchBatchView.as_view(), name="punch-batch"),
    path("agent/heartbeat/", HeartbeatView.as_view(), name="agent-heartbeat"),
    path("agent/jobs/claim/", JobClaimView.as_view(), name="agent-job-claim"),
    path("agent/jobs/<uuid:pk>/complete/", JobCompleteView.as_view(), name="agent-job-complete"),
]
