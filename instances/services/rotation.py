import logging
import secrets
import string
from typing import Protocol

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from instances.models import DatabaseInstance, PasswordRotationLog

logger = logging.getLogger("instances.rotation")

# Strong yet DSN/shell-friendly punctuation set (avoids quotes, whitespace, '@', ':', '/', '?').
SAFE_SPECIAL_CHARS = "!^*_-+="


def generate_strong_password(length: int | None = None) -> str:
    """Generate a cryptographically secure random password with guaranteed character diversity."""
    target_length = int(length or getattr(settings, "PASSWORD_ROTATION_LENGTH", 24))
    if target_length < 12:
        raise ValueError("Password length must be at least 12 characters.")

    required_groups = (
        string.ascii_uppercase,
        string.ascii_lowercase,
        string.digits,
        SAFE_SPECIAL_CHARS,
    )
    chars: list[str] = []
    for group in required_groups:
        chars.append(secrets.choice(group))
        chars.append(secrets.choice(group))

    alphabet = "".join(required_groups)
    while len(chars) < target_length:
        chars.append(secrets.choice(alphabet))

    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


class CredentialApplier(Protocol):
    """Extension hook for propagating rotated passwords to real database engines."""

    def apply_password(self, instance: DatabaseInstance, new_password: str) -> None: ...


class LocalRecordCredentialApplier:
    """Default applier that records password rotation locally without requiring live DB admin access.

    In production, replace or dispatch by `instance.engine` to execute engine-specific
    ALTER USER / SET PASSWORD statements before committing the new secret.
    """

    def apply_password(self, instance: DatabaseInstance, new_password: str) -> None:
        logger.debug(
            "Prepared rotated credential for instance=%s (%s:%s, user=%s)",
            instance.name,
            instance.host,
            instance.port,
            instance.username,
        )


def rotate_instance_password(
    instance: DatabaseInstance,
    trigger_source: str = PasswordRotationLog.TriggerSource.SCHEDULED,
    applier: CredentialApplier | None = None,
) -> PasswordRotationLog:
    """Rotate a single database instance's password and persist an encrypted audit log."""
    active_applier = applier or LocalRecordCredentialApplier()
    new_password = generate_strong_password()

    try:
        active_applier.apply_password(instance, new_password)
        now = timezone.now()
        with transaction.atomic():
            instance.password = new_password
            instance.password_rotated_at = now
            instance.save(update_fields=["password", "password_rotated_at", "updated_at"])
            log = PasswordRotationLog.objects.create(
                instance=instance,
                username=instance.username,
                encrypted_password=new_password,
                trigger_source=trigger_source,
                status=PasswordRotationLog.Status.SUCCESS,
            )
        logger.info(
            "Rotated password successfully for instance_id=%s name=%s trigger=%s",
            instance.id,
            instance.name,
            trigger_source,
        )
        return log
    except Exception as exc:
        logger.exception(
            "Password rotation failed for instance_id=%s name=%s: %s",
            instance.id,
            instance.name,
            exc,
        )
        return PasswordRotationLog.objects.create(
            instance=instance,
            username=instance.username,
            encrypted_password="",
            trigger_source=trigger_source,
            status=PasswordRotationLog.Status.FAILED,
            error_message=str(exc),
        )


def rotate_all_passwords(
    trigger_source: str = PasswordRotationLog.TriggerSource.SCHEDULED,
    applier: CredentialApplier | None = None,
) -> dict:
    """Rotate passwords for every managed database instance with per-instance fault isolation."""
    instances = list(DatabaseInstance.objects.order_by("id"))
    succeeded = 0
    failed_ids: list[int] = []

    for instance in instances:
        log = rotate_instance_password(
            instance,
            trigger_source=trigger_source,
            applier=applier,
        )
        if log.status == PasswordRotationLog.Status.SUCCESS:
            succeeded += 1
        else:
            failed_ids.append(instance.id)

    summary = {
        "total": len(instances),
        "succeeded": succeeded,
        "failed": len(failed_ids),
        "failed_instance_ids": failed_ids,
    }
    logger.info("Batch password rotation finished: %s", summary)
    return summary
