# django-attendance

Staff attendance from ZKTeco biometric devices, as a reusable Django app.

- On-site agent (`agent/`) pulls punches from devices with pyzk and uploads them.
- This app stores punches, applies shifts and computes each person's daily status.
- A REST API (OpenAPI) serves devices, people, punches, shifts, daily records and reports.

```bash
pip install django-attendance
```

```python
INSTALLED_APPS += ["rest_framework", "django_filters", "drf_spectacular", "attendance"]
urlpatterns += [path("attendance/", include("attendance.urls"))]
```

```bash
python manage.py migrate
python manage.py create_api_key --tenant my-facility --name "Gate agent" --scope agent --timezone Africa/Nairobi
```

Docs: [docs/README.md](docs/README.md). Development: `pip install -e ".[dev]" && python -m pytest`.
