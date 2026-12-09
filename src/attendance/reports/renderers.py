import csv
import io

from openpyxl import Workbook
from rest_framework.renderers import BaseRenderer


def _rows(data):
    if isinstance(data, dict):  # an error body
        return [data]
    return list(data or [])


class CSVRenderer(BaseRenderer):
    media_type = "text/csv"
    format = "csv"
    charset = "utf-8"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        rows = _rows(data)
        buf = io.StringIO()
        if rows:
            writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        return buf.getvalue().encode("utf-8")


class XLSXRenderer(BaseRenderer):
    media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    format = "xlsx"
    charset = None
    render_style = "binary"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        rows = _rows(data)
        wb = Workbook()
        ws = wb.active
        ws.title = "Attendance"
        if rows:
            ws.append(list(rows[0]))
            for row in rows:
                ws.append([str(v) if isinstance(v, (dict, list)) else v for v in row.values()])
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
