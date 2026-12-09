from django.db import transaction

from ..models import Punch
from .daily import local_today, recompute_recent


def map_device_user(device_user, person) -> int:
    """Link a device user to a person (or unlink with None) and move their punches with them."""
    old = device_user.person
    with transaction.atomic():
        device_user.person = person
        device_user.save(update_fields=["person"])
        punches = Punch.objects.filter(device=device_user.device, device_user_id=device_user.device_user_id)
        updated = punches.update(person=person)
    first = punches.order_by("timestamp").values_list("timestamp", flat=True).first()
    if first is not None:
        for who in {p for p in (old, person) if p is not None}:
            recompute_recent(who, first.astimezone(who.tenant.tz).date(), local_today(who.tenant))
    return updated
