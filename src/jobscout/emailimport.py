"""Import saved alert emails (.eml, .mbox). Reads local files only; links are never followed."""
from __future__ import annotations

import mailbox
import re
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
from pathlib import Path

from .paste import ROLE_WORDS
from .textutil import strip_html

# Alert senders: the sender name is the site, not the employer.
BOARD_DOMAINS = ("linkedin", "naukri", "indeed", "foundit", "monster", "glassdoor", "internshala",
                 "cutshort", "instahyre", "wellfound", "angel.co", "noreply", "no-reply", "jobalert")


def read_messages(path: Path) -> list[EmailMessage]:
    if path.suffix.lower() == ".mbox":
        return [BytesParser(policy=policy.default).parsebytes(m.as_bytes()) for m in mailbox.mbox(str(path))]
    return [BytesParser(policy=policy.default).parse(open(path, "rb"))]


def message_text(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    body = part.get_content()
    return strip_html(body) if part.get_content_type() == "text/html" else body


def sender_company(msg: EmailMessage) -> str | None:
    name, addr = parseaddr(msg.get("From", ""))
    host = addr.lower()
    if any(b in host for b in BOARD_DOMAINS) or any(b in name.lower() for b in BOARD_DOMAINS):
        return None
    return name.strip() or None


def split_alert(text: str) -> list[str]:
    """An alert digest lists many jobs; cut it into blocks that each end at a link and mention a role."""
    blocks, cur = [], []
    for line in text.splitlines():
        if not line.strip():
            continue                      # blank lines inside a job card are ignored
        cur.append(line.strip())
        if re.search(r"https?://", line):
            blk = "\n".join(cur[-4:])
            if ROLE_WORDS.search(blk):
                blocks.append(blk)
            cur = []
        elif len(cur) > 8:
            cur = cur[-4:]
    return blocks


def extract_leads(path: Path) -> list[dict]:
    out = []
    for msg in read_messages(path):
        text = message_text(msg)
        subject = str(msg.get("Subject", "")).strip()
        hint = sender_company(msg)
        blocks = split_alert(text)
        if len(blocks) >= 2:
            out += [{"text": b, "company_hint": None, "subject": subject} for b in blocks]
        elif text.strip():
            out.append({"text": f"{subject}\n{text}", "company_hint": hint, "subject": subject})
    return out
