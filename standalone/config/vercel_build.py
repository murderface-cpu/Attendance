"""Vercel build step: apply migrations to the project's database."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402
from django.core.management import call_command  # noqa: E402

django.setup()
if os.environ.get("DATABASE_URL"):
    call_command("migrate", "--noinput")
else:
    print("DATABASE_URL is not set; skipping migrations.")
