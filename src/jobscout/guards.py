"""The zero-account rule, enforced in code. Used by `jobscout doctor` and by the test-suite."""
from __future__ import annotations

import re
from pathlib import Path

# Anything that would read a key from the environment or send credentials of any kind.
FORBIDDEN = re.compile(
    r"os\.environ|getenv|authorization|api[_-]?key|x-api|bearer|cookie|password|secret|basic[_ ]auth",
    re.I,
)


def audited_files() -> list[Path]:
    root = Path(__file__).resolve().parent
    return sorted((root / "sources").glob("*.py")) + [root / "net.py", root / "extras" / "ollama.py", root / "updater.py"]


def audit_sources() -> list[dict]:
    """Return every offending line in adapters and the network module (empty list = clean)."""
    bad = []
    for f in audited_files():
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if FORBIDDEN.search(line):
                bad.append({"file": f.name, "line": n, "text": line.strip()})
    return bad
