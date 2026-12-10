"""Vercel build step: apply migrations to the project's database."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "standalone.settings")

import django  # noqa: E402
from django.core.management import call_command  # noqa: E402

django.setup()
if os.environ.get("DATABASE_URL"):
    call_command("migrate", "--noinput")
else:
    print("DATABASE_URL is not set; skipping migrations.")
