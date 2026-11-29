"""OPTIONAL extra: rephrase a score explanation with a model running on THIS machine (Ollama).

Kept outside the core on purpose. It is never imported by the scan, filter, score or trust code, never changes a score
(the number is printed from the deterministic breakdown, not from the model), and it refuses any host that is not loopback,
so the explanation text never leaves your computer. It needs no account or key. Off unless you pass --rephrase.
"""
from __future__ import annotations

import ipaddress
import json
import urllib.request
from urllib.parse import urlparse

DEFAULT_URL = "http://127.0.0.1:11434"


class LocalModelUnavailable(Exception):
    pass


def require_loopback(url: str) -> None:
    host = urlparse(url).hostname or ""
    ok = host == "localhost"
    try:
        ok = ok or ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    if not ok:
        raise ValueError(f"local-model host must be loopback (127.0.0.1 / localhost), got {host!r}")


def build_prompt(title: str, company: str, lines: list[str]) -> str:
    return ("Rewrite this job-match explanation in two or three plain, friendly sentences for a fresher. "
            "Use only the facts given. Do not invent facts, do not give a number or score, and do not advise paying anyone.\n\n"
            f"Role: {title} at {company}\n" + "\n".join(f"- {l}" for l in lines))


def rephrase(title: str, company: str, lines: list[str], model: str = "llama3.2", base_url: str = DEFAULT_URL,
             opener=None, timeout: float = 60) -> str:
    require_loopback(base_url)
    body = json.dumps({"model": model, "prompt": build_prompt(title, company, lines), "stream": False}).encode()
    req = urllib.request.Request(base_url.rstrip("/") + "/api/generate", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
            return json.loads(r.read().decode())["response"].strip()
    except (OSError, ValueError, KeyError) as e:
        raise LocalModelUnavailable(f"no local model answered at {base_url} ({e}). Is Ollama running with model {model!r}?") from e
