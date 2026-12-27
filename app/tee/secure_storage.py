"""
TEE Secure Storage
~~~~~~~~~~~~~~~~~~~
Encrypted key-value store backed by the enclave sealing key.
All secrets are AES-256-GCM encrypted before being written to disk.
The storage file is at TEE_SECRETS_PATH (default: tee/secrets.enc).
"""

import os
import json
import logging
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

_store_lock = threading.Lock()


def _storage_path() -> Path:
    return Path(os.getenv("TEE_SECRETS_PATH", "tee/secrets.enc"))


def _load_store(raise_on_error: bool = False) -> dict:
    """Load and decrypt the entire secret store from disk."""
    path = _storage_path()
    if not path.exists():
        return {}
    try:
        from . import enclave
        sealed = path.read_bytes()
        plain  = enclave.unseal_data(sealed)
        return json.loads(plain.decode("utf-8"))
    except Exception as exc:
        if raise_on_error:
            raise RuntimeError(
                f"Existing sealed store at {path} could not be decrypted with current key."
            ) from exc
        logger.warning("[SecureStorage] Existing store could not be decrypted with current key (%s).", exc or "InvalidTag")
        return {}


def _save_store(store: dict) -> None:
    """Encrypt and atomically persist the secret store to disk with owner-only perms."""
    try:
        from . import enclave
        path = _storage_path()
        plain  = json.dumps(store).encode("utf-8")
        sealed = enclave.seal_data(plain)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(path.suffix + ".tmp")
        tmp_path.write_bytes(sealed)
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        os.replace(tmp_path, path)
    except Exception as exc:
        logger.error("[SecureStorage] Failed to save store: %s", exc)
        raise


# ── Public API ─────────────────────────────────────────────────────

def store_secret(key: str, value: str) -> bool:
    """Seal and store a secret by key. Returns True on success."""
    try:
        with _store_lock:
            store = _load_store(raise_on_error=True)
            store[key] = value
            _save_store(store)
        logger.info("[SecureStorage] Secret '%s' stored.", key)
        return True
    except Exception as exc:
        logger.error("[SecureStorage] store_secret error: %s", exc)
        return False


def retrieve_secret(key: str, default: str = "") -> str:
    """Retrieve and unseal a secret by key."""
    try:
        with _store_lock:
            store = _load_store()
        return store.get(key, default)
    except Exception as exc:
        logger.error("[SecureStorage] retrieve_secret error: %s", exc)
        return default


def delete_secret(key: str) -> bool:
    """Remove a secret from the store."""
    try:
        with _store_lock:
            store = _load_store(raise_on_error=True)
            if key in store:
                del store[key]
                _save_store(store)
                logger.info("[SecureStorage] Secret '%s' deleted.", key)
                return True
        return False
    except Exception as exc:
        logger.error("[SecureStorage] delete_secret error: %s", exc)
        return False


def list_secret_keys() -> list[str]:
    """Return the list of secret keys (NOT values)."""
    try:
        with _store_lock:
            return list(_load_store().keys())
    except Exception:
        return []


def get_store_info() -> dict:
    """Return metadata about the secret store."""
    keys = list_secret_keys()
    path = _storage_path()
    return {
        "path":         str(path),
        "exists":       path.exists(),
        "secret_count": len(keys),
        "keys":         keys,
        "encrypted":    True,
        "algorithm":    "AES-256-GCM",
    }
