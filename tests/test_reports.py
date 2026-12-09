import csv
import io
from datetime import date

import pytest
from openpyxl import load_workbook

from attendance.models import DailyRecord, Person


@pytest.fixture
def records(tenant):
    ann = Person.objects.create(tenant=tenant, external_id="s1", name="Ann", department="Lab")
    ben = Person.objects.create(tenant=tenant, external_id="s2", name="Ben", department="Lab")
    rows = [
        (ann, 1, "present", 480, 0, 30), (ann, 2, "late", 450, 20, 0), (ann, 3, "absent", 0, 0, 0),
        (ben, 1, "leave", 0, 0, 0), (ben, 2, "off", 120, 0, 0),
    ]
    for person, d, st, worked, late, ot in rows:
        DailyRecord.objects.create(tenant=tenant, person=person, date=date(2026, 12, d), status=st,
                                   worked_min=worked, late_min=late, overtime_min=ot)


URL = "/attendance/reports/summary/?from=2026-12-01&to=2026-12-31"


def test_summary_by_person(host_client, records):
    rows = {r["name"]: r for r in host_client.get(URL).json()}
    ann = rows["Ann"]
    assert (ann["scheduled_days"], ann["present_days"], ann["late_days"], ann["absent_days"]) == (3, 2, 1, 1)
    assert (ann["worked_min"], ann["late_min"], ann["overtime_min"]) == (930, 20, 30)
    assert rows["Ben"]["leave_days"] == 1 and rows["Ben"]["scheduled_days"] == 1


def test_summary_by_department(host_client, records):
    rows = host_client.get(URL + "&group=department").json()
    assert len(rows) == 1 and rows[0]["department"] == "Lab"
    assert rows[0]["worked_min"] == 1050


def test_csv_export(host_client, records):
    r = host_client.get(URL + "&format=csv")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    assert 'attachment; filename="attendance-2026-12-01-2026-12-31.csv"' == r["Content-Disposition"]
    rows = list(csv.DictReader(io.StringIO(r.content.decode())))
    assert {row["name"] for row in rows} == {"Ann", "Ben"}


def test_xlsx_export(host_client, records):
    r = host_client.get(URL + "&format=xlsx")
    assert r.status_code == 200
    sheet = load_workbook(io.BytesIO(r.content)).active
    assert sheet.cell(1, 1).value == "person_id" and sheet.max_row == 3


def test_range_validation(host_client, records):
    assert host_client.get("/attendance/reports/summary/?from=2026-12-31&to=2026-12-01").status_code == 400
    assert host_client.get("/attendance/reports/summary/?from=2024-01-01&to=2026-12-01").status_code == 400
