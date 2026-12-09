from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import conf
from ..reports.renderers import CSVRenderer, XLSXRenderer
from ..reports.summary import GROUP_FIELDS, summarize
from .base import HostAPIMixin
from .views_host import _parse_date


class ReportSummaryView(HostAPIMixin, APIView):
    renderer_classes = [JSONRenderer, CSVRenderer, XLSXRenderer]

    @extend_schema(parameters=[
        OpenApiParameter("from", str, required=True), OpenApiParameter("to", str, required=True),
        OpenApiParameter("group", str, enum=list(GROUP_FIELDS)), OpenApiParameter("department", str),
        OpenApiParameter("format", str, enum=["json", "csv", "xlsx"]),
    ], responses={200: dict})
    def get(self, request):
        start = _parse_date(request.query_params.get("from", ""), "from")
        end = _parse_date(request.query_params.get("to", ""), "to")
        if end < start:
            raise ValidationError({"to": ["Must be on or after from."]})
        if (end - start).days + 1 > conf.get("REPORT_MAX_DAYS"):
            raise ValidationError({"to": [f"At most {conf.get('REPORT_MAX_DAYS')} days per report."]})
        group = request.query_params.get("group", "person")
        if group not in GROUP_FIELDS:
            raise ValidationError({"group": [f"One of {', '.join(GROUP_FIELDS)}."]})
        rows = summarize(self.tenant, start, end, group, request.query_params.get("department") or None)
        response = Response(rows)
        fmt = request.accepted_renderer.format
        if fmt in ("csv", "xlsx"):
            response["Content-Disposition"] = f'attachment; filename="attendance-{start}-{end}.{fmt}"'
        return response
