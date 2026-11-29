from __future__ import annotations

from .ats import Ashby, Greenhouse, Lever
from .base import Adapter
from .careers import CareersPage

ADAPTERS: dict[str, Adapter] = {a.name: a for a in (Greenhouse(), Lever(), Ashby(), CareersPage())}


def declared_hosts() -> dict[str, tuple[str, ...]]:
    return {n: a.hosts for n, a in ADAPTERS.items()}
