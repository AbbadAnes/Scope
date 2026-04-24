from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Secret
from app.utils.crypto import decrypt_value, encrypt_value


def set_secret(db: Session, key_name: str, value: str) -> None:
    encrypted = encrypt_value(value)
    row = db.scalar(select(Secret).where(Secret.key_name == key_name))
    if row is None:
        row = Secret(
            key_name=key_name,
            encrypted_value=encrypted,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.add(row)
        return
    row.encrypted_value = encrypted
    row.updated_at = datetime.utcnow()


def has_secret(db: Session, key_name: str) -> bool:
    row = db.scalar(select(Secret.id).where(Secret.key_name == key_name))
    return row is not None


def get_secret(db: Session, key_name: str) -> str | None:
    row = db.scalar(select(Secret).where(Secret.key_name == key_name))
    if row is None:
        return None
    return decrypt_value(row.encrypted_value)


def clear_secret(db: Session, key_name: str) -> bool:
    row = db.scalar(select(Secret).where(Secret.key_name == key_name))
    if row is None:
        return False
    db.delete(row)
    return True
