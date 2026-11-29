"""Optional local password for the dashboard when it is served on a private network.

This is not an account: the salted scrypt hash lives in your own data folder and nothing leaves the machine.
HTTP Basic over plain HTTP is readable on the LAN; use it only on a network you trust, or tunnel over SSH.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from pathlib import Path

FILE = "dashboard_auth.json"


def _hash(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32).hex()


def set_password(home: Path, password: str) -> None:
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    salt = secrets.token_bytes(16)
    f = Path(home) / FILE
    f.write_text(json.dumps({"salt": salt.hex(), "hash": _hash(password, salt)}))
    f.chmod(0o600)


def enabled(home: Path) -> bool:
    return (Path(home) / FILE).exists()


def verify(home: Path, password: str) -> bool:
    try:
        d = json.loads((Path(home) / FILE).read_text())
    except (OSError, ValueError):
        return False
    return secrets.compare_digest(_hash(password, bytes.fromhex(d["salt"])), d["hash"])
