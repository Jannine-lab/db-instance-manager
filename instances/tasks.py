from datetime import date

from celery import shared_task

from instances.models import PasswordRotationLog
from instances.services import collect_daily_stats, rotate_all_passwords


@shared_task(
    bind=True,
    name="instances.tasks.rotate_all_instance_passwords",
    max_retries=3,
    default_retry_delay=60,
)
def rotate_all_instance_passwords(self) -> dict:
    return rotate_all_passwords(trigger_source=PasswordRotationLog.TriggerSource.SCHEDULED)


@shared_task(
    bind=True,
    name="instances.tasks.collect_daily_instance_stats",
    max_retries=3,
    default_retry_delay=60,
)
def collect_daily_instance_stats(self, stat_date_str: str | None = None) -> dict:
    target_date = date.fromisoformat(stat_date_str) if stat_date_str else None
    return collect_daily_stats(stat_date=target_date)
