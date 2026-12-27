"""Field-level encryption using Fernet (AES-128-CBC + HMAC-SHA256)."""

from __future__ import annotations

import base64
import hashlib
import logging
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

logger = logging.getLogger("cropcycle.encryption")
PREFIX = "enc::"


def _derive_fernet_key(secret: str) -> bytes:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _get_cipher() -> Fernet:
    settings = get_settings()
    raw_key = settings.field_encryption_key
    if not raw_key:
        logger.warning("FIELD_ENCRYPTION_KEY not set; using ephemeral derived dev key. Set it in production.")
        raw_key = f"{settings.app_name}-dev-key"
    try:
        return Fernet(raw_key.encode("utf-8"))
    except Exception:
        return Fernet(_derive_fernet_key(raw_key))


def encrypt_field(value: Optional[str]) -> Optional[str]:
    if value is None or value == "" or value.startswith(PREFIX):
        return value
    token = _get_cipher().encrypt(value.encode("utf-8")).decode("utf-8")
    return f"{PREFIX}{token}"


def decrypt_field(value: Optional[str]) -> Optional[str]:
    if value is None or not value.startswith(PREFIX):
        return value
    token = value[len(PREFIX) :]
    try:
        return _get_cipher().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        logger.error("Failed to decrypt field value (invalid token or wrong key).")
        return "[ENCRYPTED]"
