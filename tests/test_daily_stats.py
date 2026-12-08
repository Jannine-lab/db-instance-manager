from datetime import date

import pytest
from celery.schedules import crontab
from django.conf import settings
from rest_framework import status

from instances.models import Cluster, DailyInstanceStat, DatabaseInstance, Department
from instances.tasks import collect_daily_instance_stats


def test_celery_beat_configures_midnight_daily_stats():
    schedule = settings.CELERY_BEAT_SCHEDULE["collect-daily-instance-stats-midnight"]
    assert schedule["task"] == "instances.tasks.collect_daily_instance_stats"
    assert schedule["schedule"] == crontab(hour=0, minute=0)
    assert settings.CELERY_TIMEZONE == "Asia/Shanghai"


@pytest.mark.django_db
def test_daily_stats_aggregation_and_idempotency(department: Department, cluster: Cluster):
    dept_b = Department.objects.create(name="风控部", code="risk")
    cluster_b = Cluster.objects.create(name="华南备集群", code="mysql-prod-sz-01")

    # (department, cluster): 2 instances (1 active, 1 maintenance)
    inst1 = DatabaseInstance.objects.create(
        name="stat-db-1",
        engine=DatabaseInstance.Engine.MYSQL,
        host="10.10.0.1",
        port=3306,
        status=DatabaseInstance.Status.ACTIVE,
        department=department,
        cluster=cluster,
        username="u1",
        password="SecretPassword!1",
    )
    DatabaseInstance.objects.create(
        name="stat-db-2",
        engine=DatabaseInstance.Engine.MYSQL,
        host="10.10.0.2",
        port=3306,
        status=DatabaseInstance.Status.MAINTENANCE,
        department=department,
        cluster=cluster,
        username="u2",
        password="SecretPassword!2",
    )
    # (dept_b, cluster_b): 1 active instance
    inst3 = DatabaseInstance.objects.create(
        name="stat-db-3",
        engine=DatabaseInstance.Engine.POSTGRESQL,
        host="10.10.0.3",
        port=5432,
        status=DatabaseInstance.Status.ACTIVE,
        department=dept_b,
        cluster=cluster_b,
        username="u3",
        password="SecretPassword!3",
    )

    first_run = collect_daily_instance_stats.delay("2026-12-08").get()
    assert first_run == {
        "stat_date": "2026-12-08",
        "groups_recorded": 2,
        "total_instances": 3,
        "stale_deleted": 0,
    }

    # Re-run for the exact same date -> idempotent, zero duplicate rows
    second_run = collect_daily_instance_stats.delay("2026-12-08").get()
    assert second_run["groups_recorded"] == 2
    assert DailyInstanceStat.objects.filter(stat_date=date(2026, 12, 8)).count() == 2

    row_a = DailyInstanceStat.objects.get(
        stat_date=date(2026, 12, 8),
        department=department,
        cluster=cluster,
    )
    assert row_a.instance_count == 2
    assert row_a.active_count == 1

    # Delete inst3 & inst1 and re-run same day -> stale group removed, counts refreshed cleanly
    inst3.delete()
    inst1.delete()
    third_run = collect_daily_instance_stats.delay("2026-12-08").get()
    assert third_run == {
        "stat_date": "2026-12-08",
        "groups_recorded": 1,
        "total_instances": 1,
        "stale_deleted": 1,
    }
    row_a.refresh_from_db()
    assert row_a.instance_count == 1
    assert row_a.active_count == 0


@pytest.mark.django_db
def test_daily_stats_query_and_manual_collect_api(
    api_client,
    database_instance: DatabaseInstance,
    department: Department,
    cluster: Cluster,
):
    collect_resp = api_client.post(
        "/api/v1/stats/daily/collect/",
        {"stat_date": "2026-12-08"},
        format="json",
    )
    assert collect_resp.status_code == status.HTTP_200_OK
    assert collect_resp.data["groups_recorded"] == 1
    assert collect_resp.data["total_instances"] == 1

    list_resp = api_client.get(
        f"/api/v1/stats/daily/?stat_date=2026-12-08&department={department.id}&cluster={cluster.id}"
    )
    assert list_resp.status_code == status.HTTP_200_OK
    assert list_resp.data["count"] == 1
    item = list_resp.data["results"][0]
    assert item["department_name"] == department.name
    assert item["cluster_name"] == cluster.name
    assert item["instance_count"] == 1
    assert item["active_count"] == 1
