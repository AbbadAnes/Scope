from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


class CryptoError(RuntimeError):
    pass


def _get_fernet() -> Fernet:
    key = settings.settings_master_key
    if not key:
        raise CryptoError("SETTINGS_MASTER_KEY is not set")
    try:
        return Fernet(key)
    except Exception as exc:  # noqa: BLE001
        raise CryptoError("Invalid SETTINGS_MASTER_KEY format") from exc


def encrypt_value(value: str) -> str:
    fernet = _get_fernet()
    return fernet.encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_value(value: str) -> str:
    fernet = _get_fernet()
    try:
        return fernet.decrypt(value.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise CryptoError("Unable to decrypt value with current SETTINGS_MASTER_KEY") from exc
