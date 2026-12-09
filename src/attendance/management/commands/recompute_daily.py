from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError

from attendance.models import Tenant
from attendance.services.daily import ensure_day, local_today


class Command(BaseCommand):
    help = "Recompute daily records (default: yesterday in each tenant's timezone). Run nightly."

    def add_arguments(self, parser):
        parser.add_argument("--date", help="Last day to recompute, YYYY-MM-DD (default: yesterday)")
        parser.add_argument("--days", type=int, default=1, help="How many days ending at --date")
        parser.add_argument("--tenant", help="Only this tenant external_id")

    def handle(self, *args, **opts):
        tenants = Tenant.objects.all()
        if opts["tenant"]:
            tenants = tenants.filter(external_id=opts["tenant"])
            if not tenants.exists():
                raise CommandError(f"Unknown tenant {opts['tenant']}")
        for tenant in tenants:
            last = date.fromisoformat(opts["date"]) if opts["date"] else local_today(tenant) - timedelta(days=1)
            for offset in range(opts["days"]):
                day = last - timedelta(days=offset)
                ensure_day(tenant, day, force=True)
                self.stdout.write(f"{tenant.external_id}: recomputed {day}")
