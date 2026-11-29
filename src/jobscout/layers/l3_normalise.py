"""L3 — India-specific normalisation: experience, pay, notice, eligibility, bond, mode, stack, city."""
from __future__ import annotations

import re

from ..packs import CityDB, Taxonomy
from ..textutil import strip_html

_Y = r"(?:years?|yrs?|yr)"


# ------------------------------------------------------------------ experience
def parse_experience(title: str, text: str = "") -> dict:
    """'0-1 yrs', '3-5 years', 'SDE-2', 'Trainee', 'GET', 'Associate', 'Junior', 'Intern' -> min/max/level."""
    title = title or ""
    low = f"{title}\n{text or ''}".lower()
    tl = title.lower()
    lo = hi = None
    src = None

    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)\s*\+?\s*" + _Y + r"\b", low)
    if m:
        lo, hi, src = float(m[1]), float(m[2]), "range"
    else:
        m = re.search(r"(\d+(?:\.\d+)?)\s*\+\s*" + _Y + r"\b", low) or re.search(
            r"(?:minimum|min\.?|at least)\s*(?:of\s*)?(\d+(?:\.\d+)?)\s*" + _Y + r"\b", low
        )
        if not m:
            m = re.search(
                r"(\d+(?:\.\d+)?)\s*" + _Y + r"\s*(?:of\s*)?(?:relevant\s*|hands[- ]on\s*|work\s*|professional\s*|industry\s*)?experience",
                low,
            )
        if m:
            lo, hi, src = float(m[1]), None, "min"
        else:
            m = re.search(r"(\d+)\s*months?\s*(?:of\s*)?(?:work\s*|relevant\s*)?experience", low)
            if m:
                lo, hi, src = round(int(m[1]) / 12, 2), None, "months"

    # level from the title
    level = None
    if re.search(r"\bintern(ship)?s?\b", tl):
        level = "intern"
    elif re.search(r"\b(trainee|freshers?|apprentice)\b", tl) or re.search(r"\bGET\b", title):
        level = "fresher"
    elif re.search(r"\b(sr\.?|senior)\b|\bsde[- ]?(?:3|iii)\b|\b(lead|principal|staff|architect|head|director|vp)\b|\bmanager\b", tl):
        level = "lead" if re.search(r"\b(lead|principal|staff|architect|head|director|vp)\b|engineering manager", tl) else "senior"
    elif re.search(r"\bsde[- ]?(?:2|ii)\b|software engineer[- ]?(?:2|ii)\b", tl):
        level = "mid"
    elif re.search(r"\b(junior|jr\.?|associate)\b|\bsde[- ]?(?:1|i)\b|software engineer[- ]?(?:1|i)\b", tl):
        level = "junior"

    defaults = {"intern": (0.0, 0.0), "fresher": (0.0, 1.0), "junior": (0.0, 2.0), "mid": (2.0, 5.0),
                "senior": (5.0, None), "lead": (8.0, None)}
    if lo is None and level:
        lo, hi = defaults[level]
        src = "title"
    elif lo is None and re.search(r"\b(freshers?|entry[- ]level|campus (hiring|drive)|recent graduates?|0 ?(?:-|to) ?1)\b", low):
        lo, hi, src = 0.0, 1.0, "fresher-keyword"

    if level is None and lo is not None:
        level = ("fresher" if (hi is not None and hi <= 1) or lo == 0 and hi is None else
                 "junior" if lo < 2 else "mid" if lo < 5 else "senior" if lo < 8 else "lead")
    if level is None:
        level = "unknown"
    friendly = level in ("intern", "fresher") or (lo is not None and lo <= 1)
    return {"min": lo, "max": hi, "level": level, "source": src, "fresher_friendly": friendly}


# ------------------------------------------------------------------ pay
_MULT = {"lpa": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "l": 1e5, "k": 1e3, "cr": 1e7}
_PAY_RE = re.compile(
    r"""(?<![\w.,])
    (?P<cur1>₹|rs\.?|inr)?\s*
    (?P<a>\d[\d,]*(?:\.\d+)?)\s*(?P<ua>(?:lpa|lakhs?|lacs?|cr|l|k)(?![a-z]))?
    (?:\s*(?:-|–|—|to)\s*(?:₹|rs\.?|inr)?\s*(?P<b>\d[\d,]*(?:\.\d+)?)\s*(?P<ub>(?:lpa|lakhs?|lacs?|cr|l|k)(?![a-z]))?)?
    \s*(?P<per>(?:per|/)\s*(?:month|mon|mo|m|year|yr|annum|anum|pa)\b|a\s+month\b|p\.?\s?[am]\.?(?![a-z])|lpa|monthly|annually|yearly)?
    """,
    re.I | re.X,
)
_FOREIGN_CCY = re.compile(r"\$|\busd\b|\bus\$|\beur\b|€|£|\bgbp\b|\bcad\b|\baud\b|\bsgd\b|\baed\b|\bchf\b|\bsek\b|\bnzd\b|\bmxn\b|\bbrl\b", re.I)
_FEE_WORDS = re.compile(r"fee|deposit|registration|refundable|kit|security amount|charges", re.I)


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def parse_pay(text: str, is_intern: bool = False) -> list[dict]:
    """'12-18 LPA', '₹1.2L/month', '₹15,00,000 p.a.', 'Stipend: ₹15,000-20,000 per month' -> annual INR.

    Stipend and CTC are kept as separate kinds. Fee amounts ('registration fee ₹1,500') are never pay.
    """
    out: list[dict] = []
    low = text or ""
    for m in _PAY_RE.finditer(low):
        cur, ua, ub, per = m["cur1"], m["ua"], m["ub"], (m["per"] or "").lower()
        if not (cur or ua or ub or per):
            continue
        window = low[max(0, m.start() - 40): m.end() + 40]
        if _FEE_WORDS.search(window) or _FOREIGN_CCY.search(window):
            continue          # fees are not pay; dollar/euro/pound salaries must never be read as rupees
        unit = (ua or ub or "").lower()
        wl0 = window.lower()
        if unit == "k" and not cur and not per and not re.search(r"stipend|salary|ctc|inr|rupee", wl0):
            continue          # "401k", "earn up to 45K": a bare k without a rupee sign or a pay period is not Indian pay
        if re.search(r"401\s*\(?k\)?", wl0):
            continue
        ma = _MULT.get((ua or ub or "").lower(), 1)
        mb = _MULT.get((ub or ua or "").lower(), 1)
        a = _num(m["a"]) * ma
        b = _num(m["b"]) * mb if m["b"] else a
        lo, hi = min(a, b), max(a, b)
        wl = window.lower()
        if "lpa" in per or (ua or ub or "").lower() in ("lpa",):
            period = "year"
        elif per:
            period = "month" if re.search(r"mon|mo\b|^/\s*m\b|^per\s*m\b|monthly|p\.?\s?m", per) else "year"
        else:
            period = "month" if (hi < 200000 and ("month" in wl or "stipend" in wl or is_intern)) else "year"
        mult = 12 if period == "month" else 1
        amin, amax = lo * mult, hi * mult
        if amax < 12000 or amax > 5e8 or hi == 0:
            continue
        kind = "stipend" if ("stipend" in wl or is_intern) else "ctc"
        out.append({
            "kind": kind, "period": period,
            "annual_min": round(amin), "annual_max": round(amax),
            "monthly_min": round(amin / 12), "monthly_max": round(amax / 12),
            "has_variable": "variable" in wl, "has_esop": "esop" in wl or "stock option" in wl,
            "raw": m.group(0).strip(),
        })
    seen, uniq = set(), []
    for p in out:
        k = (p["kind"], p["annual_min"], p["annual_max"])
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


# ------------------------------------------------------------------ notice
def parse_notice_days(text: str) -> int | None:
    low = (text or "").lower()
    m = re.search(r"(\d+)\s*(days?|weeks?|months?)\s*(?:max(?:imum)?|or less|notice)", low) or re.search(
        r"notice\s*(?:period)?\s*(?:of|up to|upto|:|-)?\s*(?:max(?:imum)?\s*)?(\d+)\s*(days?|weeks?|months?)", low
    )
    if not m:   # no explicit number: "immediate joiners" means 0
        return 0 if re.search(r"immediate(ly)?\s*(joiners?|joining|available)|join immediately|0\s*days? notice", low) else None
    n, unit = int(m[1]), m[2]
    return n * (30 if unit.startswith("month") else 7 if unit.startswith("week") else 1)


# ------------------------------------------------------------------ eligibility
_DEGREES = {
    "btech": "",
    "bca": r"\bbca\b",
    "mca": r"\bmca\b",
    "bsc_it": r"b\.?\s?sc\.?\s*\(?\s*(?:it|cs|computer)",
    "msc": r"\bm\.?\s?sc\b|\bm\.?\s?tech\b",
    "diploma": r"\bdiploma\b",
    "any_graduate": r"any graduate|any degree|any discipline",
}


def parse_eligibility(text: str) -> dict:
    t = text or ""
    low = t.lower()
    batches: set[int] = set()
    seg_re = re.compile(
        r"((?:20\d{2}\s*(?:/|,|&|-|–|to|and|or)?\s*)+)\s*(?:batch(?:es)?|pass[- ]?outs?|passed[- ]?out|graduates?|graduating)"
        r"|(?:batch(?:es)? of|class of|graduating in|pass(?:ed)? out in)\s*((?:20\d{2}\s*(?:/|,|&|-|–|to|and|or)?\s*)+)",
        re.I,
    )
    for m in seg_re.finditer(t):
        seg = m.group(1) or m.group(2)
        yrs = [int(y) for y in re.findall(r"20\d{2}", seg)]
        if len(yrs) == 2 and re.search(r"20\d{2}\s*(?:-|–|to)\s*20\d{2}", seg):
            yrs = list(range(min(yrs), max(yrs) + 1))
        batches.update(yrs)
    pct = None
    for m in re.finditer(r"(\d{2}(?:\.\d+)?)\s*%", low):
        ctx = low[max(0, m.start() - 50): m.end() + 50]
        if re.search(r"throughout|aggregate|academic|marks|percentage|10th|12th|and above|or above|minimum|criteria|eligib", ctx):
            pct = max(pct or 0, float(m[1]))
    cg = re.search(r"(\d(?:\.\d+)?)\s*\+?\s*cgpa|cgpa\s*(?:of|above|>=?|:)?\s*(\d(?:\.\d+)?)", low)
    degrees = []
    for k, rx in _DEGREES.items():
        if k == "btech":
            # "BE" must be capitalised, otherwise the English word "be" would match
            hit = re.search(r"b\.?\s?tech|bachelor of (engineering|technology)", t, re.I) or re.search(r"\bB\.?E\b", t)
        else:
            hit = re.search(rx, t, re.I)
        if hit:
            degrees.append(k)
    degrees.sort()
    return {
        "batches": sorted(batches),
        "min_percent": pct,
        "min_cgpa": float(cg[1] or cg[2]) if cg else None,
        "degrees": degrees,
        "no_backlogs": bool(re.search(r"no (?:active |pending )?backlogs?|without backlogs?|zero backlogs?", low)),
    }


# ------------------------------------------------------------------ bond / training
def parse_bond(text: str) -> dict:
    low = (text or "").lower()
    out = {"has_bond": False, "bond_months": None, "training_months": None, "raw": None}
    if re.search(r"\bno (?:service )?(?:bond|agreement)\b|\bbond[- ]free\b|without (?:a )?bond", low):
        pass
    else:
        for m in re.finditer(r"\bservice (?:agreement|bond|contract)s?\b|\bbond\b|\bminimum (?:commitment|tenure)\b|\block[- ]in(?: period)?\b", low):
            ctx = low[max(0, m.start() - 60): m.end() + 70]
            d = re.search(r"(\d+(?:\.\d+)?)\s*[- ]?\s*(years?|yrs?|months?)", ctx)
            kind = m.group(0)
            if not d:
                # commercial copy ("service agreements with customers", "bond market") is not an employee bond
                employee_ctx = re.search(r"\b(sign|candidates?|employees?|selected|training|joining|stay|serve)\b", ctx)
                business_ctx = re.search(r"\b(customers?|merchants?|clients?|vendors?|businesses|market|issuance)\b", ctx)
                if kind.startswith(("minimum", "lock")) or not employee_ctx or business_ctx:
                    continue
            out["has_bond"] = True
            if d:
                n = float(d[1])
                out["bond_months"] = int(n * 12) if d[2].startswith(("y",)) else int(n)
            out["raw"] = ctx.strip()
            break
    t = re.search(r"(\d+)\s*[- ]?\s*months?\s*(?:of\s*)?(?:paid\s*)?training|training\s*(?:period|duration)?\s*(?:of|:)?\s*(\d+)\s*months?", low)
    if t:
        out["training_months"] = int(t[1] or t[2])
    return out


# ------------------------------------------------------------------ work mode
_STRONG_REMOTE = re.compile(r"work from home|\bwfh\b|fully remote|100% remote|remote[- ]first|remote[- ](?:role|position|job|opportunity)|"
                            r"(?:this|the) (?:role|position|job) is remote", re.I)
_NOT_REMOTE = re.compile(r"not (?:open to |a |available as |offering )?remote|no remote|isn'?t remote|on-?site only", re.I)


def parse_work_mode(text: str, header: str = "") -> dict:
    """header = location/title, where a bare 'remote' is meaningful. In the body, 'remote' only counts when it
    describes the role itself ('fully remote', 'work from home'), not 'collaborate with remote teams'."""
    low = (text or "").lower()
    head = (header or "").lower()
    days = None
    m = re.search(r"(\d)\s*days?\s*(?:a week|/\s*week|per week)?\s*(?:in|from|at)\s*(?:the\s*)?office", low) or re.search(
        r"(\d)\s*days?\s*(?:wfo|onsite|on-site)", low
    )
    if m:
        days = int(m[1])
    negated = bool(_NOT_REMOTE.search(low))
    if "hybrid" in low or "hybrid" in head or days in (1, 2, 3, 4):
        mode = "hybrid"
    elif re.search(r"\bremote\b|work from home|\bwfh\b", head) and not negated:
        mode = "remote"
    elif _STRONG_REMOTE.search(low) and not negated:
        mode = "remote"
    elif re.search(r"work from office|\bwfo\b|on-?site|in[- ]office|office[- ]based", low):
        mode = "onsite"
    else:
        mode = "unspecified"
    return {"mode": mode, "office_days": days}


# ------------------------------------------------------------------ misc signals
def text_signals(title: str, text: str) -> dict:
    low = f"{title}\n{text}".lower()
    return {
        "night_shift": bool(re.search(r"night shift|rotational shifts?|24\s*[x*]\s*7|graveyard", low)),
        "us_hours": bool(re.search(r"\bus (?:shift|hours|timings?|time ?zone)|\b(?:est|pst|cst) (?:hours|shift)", low)),
        "contract_only": bool(re.search(r"contract (?:only|basis|position|role|to hire)|third[- ]party payroll|fixed[- ]term contract", low)),
        "conversion": bool(re.search(r"\bppo\b|pre-?placement offer|convert(?:ed)? to (?:a )?full[- ]time|conversion to (?:a )?full[- ]time|full[- ]time (?:offer|conversion)", low)),
        "walk_in": bool(re.search(r"walk[- ]?in", low)),
        "learning": bool(re.search(r"mentor|training|learn|buddy|upskill|onboarding|code review", low)),
        "fresher_signals": sorted(set(re.findall(r"\b(fresher|freshers|trainee|entry[- ]level|campus|graduate|intern(?:ship)?|0 ?- ?1 ?y)", low))),
        "emails": sorted(set(re.findall(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", low))),
        "whatsapp": bool(re.search(r"whats\s?app", low)),
    }


_FOREIGN_REGION = re.compile(
    r"\b(us|u\.s\.|usa|united states|north america|canada|uk|united kingdom|europe|emea|germany|france|spain|ireland|netherlands|"
    r"singapore|australia|brazil|latam|latin america|mexico|japan|china|london|new york|san francisco|seattle|chicago|toronto|dublin|"
    r"berlin|paris|sydney|tokyo|cdmx)\b", re.I)


# ------------------------------------------------------------------ the whole job
def normalise_job(raw: dict, company: dict, cities: CityDB, tax: Taxonomy) -> dict:
    """raw: {title, location, description, ...} -> structured dict stored with the job."""
    title = raw.get("title", "") or ""
    desc = strip_html(raw.get("description", "") or "")
    loc = raw.get("location", "") or ""
    blob = f"{title}\n{desc}"
    c = cities.resolve(loc) if loc else {"cities": [], "micro_markets": [], "remote": False}
    if not c["cities"] and company.get("city") and not c["remote"] and not loc.strip():
        # careers pages often omit the city; fall back to the company's own city, flagged as inferred
        c = {**cities.resolve(company["city"]), "inferred": True}
    exp = parse_experience(title, desc)
    is_intern = exp["level"] == "intern" or bool(re.search(r"\bintern", title, re.I))
    pays = parse_pay(blob, is_intern)
    stipend = next((p for p in pays if p["kind"] == "stipend"), None)
    ctc = next((p for p in pays if p["kind"] == "ctc"), None)
    mode = parse_work_mode(desc, header=f"{loc}\n{title}")
    if c["remote"] and mode["mode"] == "unspecified":
        mode["mode"] = "remote"
    sig = text_signals(title, desc)
    foreign = bool(re.search(_FOREIGN_REGION, loc) and not re.search(r"\bindia\b", loc, re.I))
    return {
        "title": title,
        "company": company.get("name", ""),
        "company_type": company.get("type", "unknown") or "unknown",
        "location_raw": loc,
        "cities": c["cities"],
        "city_key": "|".join(sorted(c["cities"])),
        "micro_markets": c["micro_markets"],
        "city_inferred": bool(c.get("inferred")),
        "remote": bool(c["remote"] or mode["mode"] == "remote"),
        "foreign_region": foreign,           # location text names another country/region (not India)
        "work_mode": mode,
        "exp": exp,
        "stipend": stipend,
        "ctc": ctc,
        "notice_days": parse_notice_days(blob),
        # "immediate joiners preferred" is a wish, not a hard limit
        "notice_soft": bool(re.search(r"immediate\W+(?:joiners?|joining)\W+(?:are\s+|is\s+)?(?:preferred|a plus|desirable|welcome)", blob, re.I)),
        "eligibility": parse_eligibility(blob),
        "bond": parse_bond(blob),
        "skills": tax.extract(blob),
        "role_family": tax.role_family(title),
        "signals": sig,
        "url": raw.get("url", ""),
        "posted_at": raw.get("posted_at"),
        "description": desc[:6000],
    }
