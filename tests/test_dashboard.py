import pytest
from django.core.management import call_command

from core.middleware import RequestTimingMiddleware
from instances.models import (
    Cluster,
    DailyInstanceStat,
    DatabaseInstance,
    Department,
    PasswordRotationLog,
)


@pytest.mark.django_db
def test_dashboard_page_renders_with_timing_header(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp["Content-Type"]
    assert RequestTimingMiddleware.HEADER_NAME in resp
    content = resp.content.decode("utf-8")
    assert "数据库实例管理系统" in content
    assert "chart-dept-cluster" in content
    assert "drawer-timing" in content


@pytest.mark.django_db
def test_seed_demo_data_command_is_idempotent():
    call_command("seed_demo_data", local_port=65530)

    dept_count = Department.objects.count()
    cluster_count = Cluster.objects.count()
    inst_count = DatabaseInstance.objects.count()
    log_count = PasswordRotationLog.objects.count()
    stat_count = DailyInstanceStat.objects.count()

    assert dept_count >= 3
    assert cluster_count >= 4
    assert inst_count >= 8
    assert log_count == inst_count
    assert stat_count >= 5

    # Second invocation must not duplicate records
    call_command("seed_demo_data", local_port=65530)
    assert Department.objects.count() == dept_count
    assert Cluster.objects.count() == cluster_count
    assert DatabaseInstance.objects.count() == inst_count
    assert PasswordRotationLog.objects.count() == log_count
    assert DailyInstanceStat.objects.count() == stat_count
