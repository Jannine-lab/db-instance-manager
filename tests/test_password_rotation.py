from datetime import timedelta

import pytest
from django.conf import settings
from django.db import connection
from rest_framework import status

from core.fields import ENCRYPTED_PREFIX, decrypt_text
from instances.models import Cluster, DatabaseInstance, Department, PasswordRotationLog
from instances.services.rotation import (
    SAFE_SPECIAL_CHARS,
    generate_strong_password,
    rotate_all_passwords,
)
from instances.tasks import rotate_all_instance_passwords


def test_generate_strong_password_meets_complexity():
    pwd_a = generate_strong_password(24)
    pwd_b = generate_strong_password(24)

    assert len(pwd_a) == 24
    assert pwd_a != pwd_b
    assert any(ch.isupper() for ch in pwd_a)
    assert any(ch.islower() for ch in pwd_a)
    assert any(ch.isdigit() for ch in pwd_a)
    assert any(ch in SAFE_SPECIAL_CHARS for ch in pwd_a)


def test_celery_beat_configures_12h_password_rotation():
    schedule = settings.CELERY_BEAT_SCHEDULE["rotate-instance-passwords-every-12h"]
    assert schedule["task"] == "instances.tasks.rotate_all_instance_passwords"
    assert schedule["schedule"] == timedelta(hours=12)


@pytest.mark.django_db
def test_scheduled_password_rotation_task_encrypts_instance_and_audit_log(
    database_instance: DatabaseInstance,
    department: Department,
    cluster: Cluster,
):
    second = DatabaseInstance.objects.create(
        name="analytics-redis-01",
        engine=DatabaseInstance.Engine.REDIS,
        host="10.0.1.20",
        port=6379,
        department=department,
        cluster=cluster,
        username="default",
        password="OldRedisPassword!123",
    )
    old_passwords = {
        database_instance.id: database_instance.password,
        second.id: second.password,
    }

    result = rotate_all_instance_passwords.delay().get()
    assert result == {
        "total": 2,
        "succeeded": 2,
        "failed": 0,
        "failed_instance_ids": [],
    }

    for inst in (database_instance, second):
        inst.refresh_from_db()
        assert inst.password != old_passwords[inst.id]
        assert inst.password_rotated_at is not None

        log = inst.rotation_logs.first()
        assert log is not None
        assert log.status == PasswordRotationLog.Status.SUCCESS
        assert log.trigger_source == PasswordRotationLog.TriggerSource.SCHEDULED
        assert log.encrypted_password == inst.password

        # Verify raw DB column in PasswordRotationLog is encrypted, not plaintext.
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT encrypted_password FROM instances_passwordrotationlog WHERE id = %s",
                [log.id],
            )
            raw_log_pwd = cursor.fetchone()[0]
        assert raw_log_pwd.startswith(ENCRYPTED_PREFIX)
        assert inst.password not in raw_log_pwd
        assert decrypt_text(raw_log_pwd) == inst.password


@pytest.mark.django_db
def test_batch_rotation_isolates_single_instance_failure(
    database_instance: DatabaseInstance,
    department: Department,
    cluster: Cluster,
):
    healthy = DatabaseInstance.objects.create(
        name="healthy-mysql-02",
        engine=DatabaseInstance.Engine.MYSQL,
        host="10.0.1.30",
        port=3306,
        department=department,
        cluster=cluster,
        username="admin",
        password="HealthyOriginal#123",
    )
    original_failing_pwd = database_instance.password

    class PartiallyFailingApplier:
        def apply_password(self, instance: DatabaseInstance, new_password: str) -> None:
            if instance.id == database_instance.id:
                raise RuntimeError("Target DB unreachable for ALTER USER")

    summary = rotate_all_passwords(applier=PartiallyFailingApplier())
    assert summary["total"] == 2
    assert summary["succeeded"] == 1
    assert summary["failed"] == 1
    assert summary["failed_instance_ids"] == [database_instance.id]

    database_instance.refresh_from_db()
    healthy.refresh_from_db()
    assert database_instance.password == original_failing_pwd
    assert healthy.password != "HealthyOriginal#123"

    failed_log = database_instance.rotation_logs.first()
    assert failed_log.status == PasswordRotationLog.Status.FAILED
    assert "ALTER USER" in failed_log.error_message


@pytest.mark.django_db
def test_manual_rotate_and_rotation_logs_api(api_client, database_instance: DatabaseInstance):
    old_pwd = database_instance.password

    rotate_resp = api_client.post(f"/api/v1/instances/{database_instance.id}/rotate-password/")
    assert rotate_resp.status_code == status.HTTP_200_OK
    assert rotate_resp.data["status"] == "success"
    assert rotate_resp.data["trigger_source"] == "manual"
    assert rotate_resp.data["has_encrypted_password"] is True
    assert "encrypted_password" not in rotate_resp.data
    assert "password" not in rotate_resp.data

    database_instance.refresh_from_db()
    assert database_instance.password != old_pwd

    logs_resp = api_client.get(f"/api/v1/instances/{database_instance.id}/rotation-logs/")
    assert logs_resp.status_code == status.HTTP_200_OK
    assert logs_resp.data["count"] == 1
    assert "encrypted_password" not in logs_resp.data["results"][0]
