from dataclasses import asdict, dataclass, field
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .. import conf
from ..models import Device, DeviceJob, DeviceUser, Punch
from .daily import recompute_for_punches

PUNCH_TYPES = {0: "in", 1: "out", 4: "in", 5: "out"}


@dataclass
class BatchResult:
    created: int = 0
    duplicates: int = 0
    unmapped: int = 0
    errors: list = field(default_factory=list)

    def as_dict(self):
        return asdict(self)


def ingest_batch(tenant, device: Device, records: list[dict]) -> BatchResult:
    result = BatchResult()
    users: dict[str, DeviceUser] = {}
    created: list[Punch] = []
    with transaction.atomic():
        for rec in records:
            uid = rec["user_id"]
            if uid not in users:
                users[uid], _ = DeviceUser.objects.select_related("person").get_or_create(
                    tenant=tenant, device=device, device_user_id=uid)
            du = users[uid]
            punch, made = Punch.objects.get_or_create(
                device=device, device_user_id=uid, timestamp=rec["timestamp"],
                defaults={
                    "tenant": tenant, "person": du.person,
                    "punch_type": PUNCH_TYPES.get(rec.get("punch"), "unknown"),
                    "verify_method": rec.get("status"), "source": "device",
                },
            )
            if not made:
                result.duplicates += 1
                continue
            result.created += 1
            if du.person_id is None:
                result.unmapped += 1
            else:
                created.append(punch)
        device.last_sync_at = timezone.now()
        device.save(update_fields=["last_sync_at"])
    recompute_for_punches(created)
    return result


def record_heartbeat(tenant, devices: list[dict]) -> int:
    now = timezone.now()
    for d in devices:
        device, _ = Device.objects.get_or_create(
            tenant=tenant, serial=d["serial"], defaults={"name": d.get("name") or d["serial"]})
        device.ip = d.get("ip") or device.ip
        device.port = d.get("port") or device.port
        if d.get("online"):
            device.last_seen_at = now
            if d.get("device_time"):
                device.clock_offset_s = int((d["device_time"] - now).total_seconds())
            for name in ("user_count", "record_count"):
                if d.get(name) is not None:
                    setattr(device, name, d[name])
        device.save()
        for u in d.get("users") or []:
            DeviceUser.objects.update_or_create(
                tenant=tenant, device=device, device_user_id=u["user_id"],
                defaults={"name_on_device": u.get("name", "")})
    return len(devices)


def claim_jobs(tenant, serials: list[str] | None = None) -> list[DeviceJob]:
    now = timezone.now()
    stale = now - timedelta(seconds=conf.get("JOB_RECLAIM_SECONDS"))
    qs = (DeviceJob.objects.select_for_update().select_related("device")
          .filter(tenant=tenant)
          .filter(Q(status="pending") | Q(status="claimed", claimed_at__lt=stale)))
    if serials is not None:
        qs = qs.filter(device__serial__in=serials)
    with transaction.atomic():
        jobs = list(qs.order_by("created_at"))
        DeviceJob.objects.filter(pk__in=[j.pk for j in jobs]).update(status="claimed", claimed_at=now)
    return jobs
