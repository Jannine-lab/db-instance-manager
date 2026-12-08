import logging
from datetime import date

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from instances.models import DailyInstanceStat, DatabaseInstance

logger = logging.getLogger("instances.statistics")


def collect_daily_stats(stat_date: date | None = None) -> dict:
    """Aggregate instance counts by (department, cluster) and idempotently persist daily stats."""
    target_date = stat_date or timezone.localdate()

    aggregated_rows = list(
        DatabaseInstance.objects.values("department_id", "cluster_id")
        .annotate(
            instance_count=Count("id"),
            active_count=Count("id", filter=Q(status=DatabaseInstance.Status.ACTIVE)),
        )
        .order_by("department_id", "cluster_id")
    )

    seen_pairs: set[tuple[int, int]] = set()
    total_instances = 0

    with transaction.atomic():
        for row in aggregated_rows:
            dept_id = row["department_id"]
            cluster_id = row["cluster_id"]
            instance_count = row["instance_count"]
            active_count = row["active_count"]

            DailyInstanceStat.objects.update_or_create(
                stat_date=target_date,
                department_id=dept_id,
                cluster_id=cluster_id,
                defaults={
                    "instance_count": instance_count,
                    "active_count": active_count,
                },
            )
            seen_pairs.add((dept_id, cluster_id))
            total_instances += instance_count

        # Remove stale dimension combinations for the same date when re-running after deletions/moves.
        existing_for_date = DailyInstanceStat.objects.filter(stat_date=target_date).values_list(
            "id", "department_id", "cluster_id"
        )
        stale_ids = [
            stat_id
            for stat_id, dept_id, cluster_id in existing_for_date
            if (dept_id, cluster_id) not in seen_pairs
        ]
        stale_deleted = 0
        if stale_ids:
            stale_deleted, _ = DailyInstanceStat.objects.filter(id__in=stale_ids).delete()

    summary = {
        "stat_date": target_date.isoformat(),
        "groups_recorded": len(seen_pairs),
        "total_instances": total_instances,
        "stale_deleted": stale_deleted,
    }
    logger.info("Daily instance statistics collected: %s", summary)
    return summary
