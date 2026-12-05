"""MultiFernet-encrypted Swiggy token storage and key rotation helpers."""

import asyncio
import logging

from cryptography.fernet import Fernet, MultiFernet

from app.db.session import db, ensure_db_connected
from app.settings import settings

logger = logging.getLogger("speak2eat.token_store")
_EPHEMERAL_DEV_FERNET_KEY = Fernet.generate_key().decode("utf-8")
_EPHEMERAL_WARNED = False


def get_multi_fernet(keys: list[str] | None = None) -> MultiFernet:
    """Build a MultiFernet from configured keys (first encrypts, all decrypt)."""
    global _EPHEMERAL_WARNED
    key_list = keys if keys is not None else settings.get_token_encryption_keys()
    if not key_list:
        if settings.app_env.strip().lower() != "dev":
            raise RuntimeError("TOKEN_ENCRYPTION_KEYS must be set when APP_ENV is not 'dev'.")
        if not _EPHEMERAL_WARNED:
            logger.warning(
                "TOKEN_ENCRYPTION_KEYS is unset in dev; using an ephemeral per-process key."
            )
            _EPHEMERAL_WARNED = True
        key_list = [_EPHEMERAL_DEV_FERNET_KEY]

    fernets = [Fernet(k.encode("utf-8")) for k in key_list]
    return MultiFernet(fernets)


def encrypt_token(plaintext: str, keys: list[str] | None = None) -> str:
    """Encrypt a plaintext Swiggy token using the primary (first) Fernet key."""
    mf = get_multi_fernet(keys)
    return mf.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_token(ciphertext: str, keys: list[str] | None = None) -> str:
    """Decrypt a ciphertext Swiggy token using any configured Fernet key."""
    mf = get_multi_fernet(keys)
    return mf.decrypt(ciphertext.encode("utf-8")).decode("utf-8")


def rotate_token(ciphertext: str, keys: list[str] | None = None) -> str:
    """Re-encrypt a ciphertext token to the newest (first) Fernet key."""
    mf = get_multi_fernet(keys)
    return mf.rotate(ciphertext.encode("utf-8")).decode("utf-8")


async def reencrypt_stored_provider_tokens(keys: list[str] | None = None) -> int:
    """Re-encrypt all stored provider_connections rows to the newest key. Returns updated count."""
    await ensure_db_connected()
    mf = get_multi_fernet(keys)
    rows = await db.providerconnection.find_many()
    updated = 0
    for row in rows:
        rotated = mf.rotate(row.encryptedToken.encode("utf-8")).decode("utf-8")
        if rotated != row.encryptedToken:
            await db.providerconnection.update(
                where={"id": row.id},
                data={"encryptedToken": rotated},
            )
            updated += 1
    logger.info("Re-encrypted %d provider_connections rows to the primary key.", updated)
    return updated


if __name__ == "__main__":
    count = asyncio.run(reencrypt_stored_provider_tokens())
    print(f"Rotated {count} provider_connections row(s).")
