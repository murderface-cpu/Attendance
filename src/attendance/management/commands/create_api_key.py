from django.core.management.base import BaseCommand

from attendance.auth import generate_key
from attendance.models import API_KEY_SCOPE_CHOICES, Tenant


class Command(BaseCommand):
    help = "Create an API key for a tenant (created if missing). Prints the key once."

    def add_arguments(self, parser):
        parser.add_argument("--tenant", required=True, help="Tenant external_id")
        parser.add_argument("--name", required=True)
        parser.add_argument("--scope", required=True, choices=[c for c, _ in API_KEY_SCOPE_CHOICES])
        parser.add_argument("--tenant-name", dest="tenant_name")
        parser.add_argument("--timezone", default=None, help="IANA timezone for a new tenant")

    def handle(self, *args, **opts):
        tenant, created = Tenant.objects.get_or_create(
            external_id=opts["tenant"],
            defaults={"name": opts["tenant_name"] or opts["tenant"], "timezone": opts["timezone"] or "UTC"},
        )
        if created:
            self.stdout.write(f"Created tenant {tenant.external_id}")
        _, raw = generate_key(tenant, opts["name"], opts["scope"])
        self.stdout.write("Store this key now; it is not shown again:")
        self.stdout.write(raw)
