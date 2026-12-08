import pytest
from cryptography.fernet import Fernet
from django.db import IntegrityError, connection
from django.db.models.deletion import ProtectedError

from core.fields import ENCRYPTED_PREFIX, decrypt_text, rotate_ciphertext
from instances.models import Cluster, DatabaseInstance, Department


@pytest.mark.django_db
def test_password_stored_as_ciphertext_and_decrypted_on_read(database_instance: DatabaseInstance):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT password FROM instances_databaseinstance WHERE id = %s",
            [database_instance.id],
        )
        raw_db_value = cursor.fetchone()[0]

    assert raw_db_value.startswith(ENCRYPTED_PREFIX)
    assert "Initial#SecretPassword123" not in raw_db_value
    assert decrypt_text(raw_db_value) == "Initial#SecretPassword123"

    reloaded = DatabaseInstance.objects.get(pk=database_instance.pk)
    assert reloaded.password == "Initial#SecretPassword123"


@pytest.mark.django_db
def test_queryset_update_encrypts_password(database_instance: DatabaseInstance):
    DatabaseInstance.objects.filter(pk=database_instance.pk).update(password="UpdatedSecret!99")

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT password FROM instances_databaseinstance WHERE id = %s",
            [database_instance.id],
        )
        raw_db_value = cursor.fetchone()[0]

    assert raw_db_value.startswith(ENCRYPTED_PREFIX)
    assert "UpdatedSecret!99" not in raw_db_value
    database_instance.refresh_from_db()
    assert database_instance.password == "UpdatedSecret!99"


@pytest.mark.django_db
def test_multifernet_key_rotation(settings, department: Department, cluster: Cluster):
    old_key = Fernet.generate_key().decode("ascii")
    new_key = Fernet.generate_key().decode("ascii")

    settings.FIELD_ENCRYPTION_KEYS = [old_key]
    instance = DatabaseInstance.objects.create(
        name="key-rotation-test-db",
        engine=DatabaseInstance.Engine.POSTGRESQL,
        host="10.0.0.10",
        port=5432,
        department=department,
        cluster=cluster,
        username="pg_user",
        password="RotateMyKey#2026",
    )

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT password FROM instances_databaseinstance WHERE id = %s",
            [instance.id],
        )
        old_raw = cursor.fetchone()[0]

    # Introduce new primary key while keeping old key for decryption.
    settings.FIELD_ENCRYPTION_KEYS = [new_key, old_key]
    assert DatabaseInstance.objects.get(pk=instance.pk).password == "RotateMyKey#2026"

    rotated_raw = rotate_ciphertext(old_raw)
    assert rotated_raw != old_raw

    # Retire old key; rotated token still decrypts with new_key alone.
    settings.FIELD_ENCRYPTION_KEYS = [new_key]
    assert decrypt_text(rotated_raw) == "RotateMyKey#2026"


@pytest.mark.django_db
def test_unique_host_port_constraint(database_instance: DatabaseInstance, department: Department, cluster: Cluster):
    with pytest.raises(IntegrityError):
        DatabaseInstance.objects.create(
            name="duplicate-endpoint-instance",
            engine=DatabaseInstance.Engine.MYSQL,
            host=database_instance.host,
            port=database_instance.port,
            department=department,
            cluster=cluster,
            username="other_user",
            password="AnotherSecret!123",
        )


@pytest.mark.django_db
def test_department_and_cluster_protected_when_in_use(
    database_instance: DatabaseInstance,
    department: Department,
    cluster: Cluster,
):
    with pytest.raises(ProtectedError):
        department.delete()

    with pytest.raises(ProtectedError):
        cluster.delete()
