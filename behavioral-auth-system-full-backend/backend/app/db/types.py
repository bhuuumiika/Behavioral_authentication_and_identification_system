"""
Custom SQLAlchemy TypeDecorators.

`EncryptedJSON` satisfies the SECURITY requirement to "encrypt stored
behavioral profiles". Any column holding derived behavioral data (feature
vectors, modality score breakdowns, model metrics) should use this type
rather than a plain JSON column, so that the raw SQLite file on disk never
contains plaintext behavioral fingerprints — even though the file itself
sits on the local shared machine.

Encryption is symmetric (Fernet / AES-128-CBC + HMAC), keyed from
`Settings.resolved_encryption_key`. Decryption happens transparently on load,
so repository and service code works with plain Python dict/list objects and
never has to think about the encryption layer.
"""
from __future__ import annotations

import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import LargeBinary
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings


def _fernet() -> Fernet:
    return Fernet(get_settings().resolved_encryption_key)


class EncryptedJSON(TypeDecorator):
    """Stores arbitrary JSON-serializable Python objects as encrypted bytes."""

    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value: Any, dialect) -> bytes | None:
        if value is None:
            return None
        plaintext = json.dumps(value, separators=(",", ":"), default=str).encode("utf-8")
        return _fernet().encrypt(plaintext)

    def process_result_value(self, value: bytes | None, dialect) -> Any:
        if value is None:
            return None
        try:
            plaintext = _fernet().decrypt(bytes(value))
        except InvalidToken as exc:
            raise ValueError(
                "Failed to decrypt behavioral data column — the configured "
                "encryption key does not match the key used to write this row."
            ) from exc
        return json.loads(plaintext.decode("utf-8"))
