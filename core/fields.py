from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models

ENCRYPTED_PREFIX = "fernet:v1:"


def get_fernet() -> MultiFernet:
    keys = getattr(settings, "FIELD_ENCRYPTION_KEYS", None)
    if not keys:
        raise ImproperlyConfigured("FIELD_ENCRYPTION_KEYS must contain at least one valid Fernet key.")

    fernets = []
    for raw_key in keys:
        key_bytes = raw_key.encode("utf-8") if isinstance(raw_key, str) else raw_key
        try:
            fernets.append(Fernet(key_bytes))
        except Exception as exc:
            raise ImproperlyConfigured(f"Invalid Fernet key in FIELD_ENCRYPTION_KEYS: {exc}") from exc
    return MultiFernet(fernets)


def encrypt_text(plaintext: str) -> str:
    token = get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{ENCRYPTED_PREFIX}{token}"


def decrypt_text(ciphertext: str) -> str:
    if not ciphertext.startswith(ENCRYPTED_PREFIX):
        raise ValueError("Stored value is missing expected encryption prefix.")
    token = ciphertext[len(ENCRYPTED_PREFIX) :].encode("ascii")
    try:
        return get_fernet().decrypt(token).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Failed to decrypt stored value with configured FIELD_ENCRYPTION_KEYS.") from exc


def rotate_ciphertext(ciphertext: str) -> str:
    if not ciphertext.startswith(ENCRYPTED_PREFIX):
        raise ValueError("Stored value is missing expected encryption prefix.")
    token = ciphertext[len(ENCRYPTED_PREFIX) :].encode("ascii")
    rotated = get_fernet().rotate(token).decode("ascii")
    return f"{ENCRYPTED_PREFIX}{rotated}"


class EncryptedTextField(models.TextField):
    description = "Fernet-encrypted text field"

    def get_prep_value(self, value):
        if value is None or value == "":
            return value
        return encrypt_text(str(value))

    def from_db_value(self, value, expression, connection):
        if value is None or value == "":
            return value
        return decrypt_text(value)

    def to_python(self, value):
        if value is None:
            return None
        return str(value)
