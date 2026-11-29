"""L7 — trust: 'signs to check', never 'this is a scam'. Each sign carries its evidence."""
from __future__ import annotations

import re
from datetime import datetime

from ..config import parse_iso

FREE_MAIL = ("gmail.com", "yahoo.com", "yahoo.in", "outlook.com", "hotmail.com", "rediffmail.com")


def _ev(text: str, rx: str, width: int = 50) -> str | None:
    m = re.search(rx, text, re.I)
    if not m:
        return None
    return "…" + text[max(0, m.start() - width): m.end() + width].replace("\n", " ").strip() + "…"


def trust_signs(norm: dict, first_seen: str | None, now: datetime, repost_count: int = 0) -> list[dict]:
    text = f"{norm['title']}\n{norm['description']}"
    signs: list[dict] = []

    def add(code: str, label: str, evidence: str | None) -> None:
        if evidence:
            signs.append({"code": code, "label": label, "evidence": evidence})

    add("fee", "Asks for money (registration, training, deposit or kit fee)",
        _ev(text, r"(registration|training|joining|security|refundable)\s*(fee|deposit|amount)|pay\s*(?:a\s*)?(?:fee|deposit)|processing fee"))
    unpaid = _ev(text, r"\bunpaid\b|no stipend|without stipend|certificate (?:only|will be provided)|stipend[: ]*(?:nil|none|0)\b")
    add("unpaid", "Unpaid or certificate-only 'internship'", unpaid if (unpaid and norm["stipend"] is None) else None)
    b = norm["bond"]
    if b["has_bond"] and (b["bond_months"] or 0) >= 24:
        add("long_bond", "Long bond or service agreement", b["raw"])
    elif b["has_bond"]:
        add("bond", "Bond or service agreement", b["raw"])
    if (b.get("training_months") or 0) >= 6 and not norm["stipend"] and not norm["ctc"]:
        add("long_training", "Long training period with no stated pay", f"{b['training_months']} months of training")
    sig = norm["signals"]
    if sig["whatsapp"] and not norm["url"]:
        add("whatsapp_only", "WhatsApp-only contact, no company page", _ev(text, r"whats\s?app"))
    free = [e for e in sig["emails"] if e.split("@")[-1] in FREE_MAIL]
    if free:
        add("free_email", "Contact uses a free email domain", free[0])
    add("body_shop", "Consultancy or body-shop wording",
        _ev(text, r"our client|client of ours|leading mnc|for one of our|multiple (?:openings|clients)|bench"))
    add("client_hidden", "Client company is not named", _ev(text, r"(?:client|company) (?:name )?(?:will be )?(?:disclosed|shared) (?:later|after|during)|confidential client"))
    if first_seen:
        age = (now - parse_iso(first_seen)).days
        if age > 60:
            add("ghost_age", "Open for more than 60 days (possible ghost job)", f"first seen {age} days ago")
    if repost_count >= 2:
        add("reposted", "Repeatedly reposted", f"reposted {repost_count} times")
    if sig["walk_in"]:
        add("walk_in", "Walk-in drive (verify date and venue before travelling)", _ev(text, r"walk[- ]?in"))
    return signs
