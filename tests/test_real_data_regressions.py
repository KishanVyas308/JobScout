"""Defects found by running JobScout against real public boards (Stripe/Palantir via Greenhouse and Lever, Linear via Ashby).

The phrasings below are paraphrased from real postings; no company text is stored.
"""
from __future__ import annotations

import pytest

from jobscout.layers import l3_normalise, l5_filters
from jobscout.layers.l3_normalise import parse_bond, parse_experience, parse_pay


# 1. dollar salaries were being read as rupees
@pytest.mark.parametrize("text", [
    "The annual salary range for this role is $186,000.00/yr - $279,000/yr",
    "Base pay: USD 144,750/yr", "OTE $100k", "salary £60,000 per year", "€70,000/yr", "US$ 235,200/yr",
])
def test_foreign_currency_is_never_read_as_rupees(text):
    assert parse_pay(text) == []


def test_rupee_pay_still_parses():
    assert parse_pay("₹12 LPA")[0]["annual_max"] == 1_200_000
    assert parse_pay("Stipend 15,000 per month")[0]["monthly_max"] == 15_000


# 3. "unlock in-person" matched the lock-in bond rule; "service agreements" in business copy is not a bond
@pytest.mark.parametrize("text", [
    "Terminal helps businesses unlock in-person revenue and grow",
    "We process service agreements with customers and merchants worldwide",
    "Work on the bond market pricing engine for our clients",
    "usage-based pricing and revenue recognition, including lock in of rates for merchants",
])
def test_commercial_copy_is_not_an_employee_bond(text):
    assert parse_bond(text)["has_bond"] is False


@pytest.mark.parametrize("text,months", [
    ("Candidates must sign a 2 year service agreement", 24), ("Bond of 18 months", 18),
    ("12 month lock-in period after joining", 12), ("Selected candidates sign a service agreement", None),
])
def test_real_bonds_are_still_caught(text, months):
    b = parse_bond(text)
    assert b["has_bond"] and b["bond_months"] == months


# 5. a plain "Manager" title is not 8+ years
def test_manager_titles():
    assert parse_experience("Product Manager, Payments")["level"] == "senior"
    assert parse_experience("Engineering Manager")["level"] == "lead"
    assert parse_experience("Director of Engineering")["level"] == "lead"


def job(cities, tax, loc, company_city="Ahmedabad", title="Software Engineer", desc="0-1 yrs. Python."):
    return l3_normalise.normalise_job({"title": title, "location": loc, "description": desc},
                                      {"name": "Acme", "type": "product", "city": company_city}, cities, tax)


# 2. the company's home city must not be stamped on roles located elsewhere
def test_company_city_is_only_a_fallback_when_no_location_is_given(cities, tax):
    assert job(cities, tax, "New York, NY")["cities"] == []
    assert job(cities, tax, "London")["cities"] == []
    assert job(cities, tax, "")["cities"] == ["Ahmedabad"] and job(cities, tax, "")["city_inferred"] is True


@pytest.mark.parametrize("loc", ["New York, NY", "San Francisco, CA", "London", "Singapore", "Toronto, Canada"])
def test_foreign_office_roles_are_filtered_with_a_reason(cities, tax, profile, cfg, loc):
    ex, _ = l5_filters.apply_filters(job(cities, tax, loc), profile, cities, cfg)
    assert {e["code"] for e in ex} & {"region", "city"}, loc


# 4. remote roles for another country must not pass even for people who opted in to remote
@pytest.mark.parametrize("loc", ["US-Remote", "Remote in the US", "North America (Remote)", "Europe (Remote)", "Singapore (Remote)"])
def test_region_locked_remote_is_excluded_even_when_opted_in(cities, tax, profile, cfg, loc):
    profile["remote"]["opt_in"] = True
    n = job(cities, tax, loc)
    assert n["remote"] and n["foreign_region"]
    ex, _ = l5_filters.apply_filters(n, profile, cities, cfg)
    assert "region" in {e["code"] for e in ex}


def test_worldwide_or_india_remote_is_allowed_when_opted_in(cities, tax, profile, cfg):
    profile["remote"]["opt_in"] = True
    for loc in ("Remote", "Remote (Worldwide)", "Remote, India", "Anywhere"):
        ex, _ = l5_filters.apply_filters(job(cities, tax, loc), profile, cities, cfg)
        assert not {e["code"] for e in ex} & {"region", "city"}, loc


def test_unknown_indian_town_warns_instead_of_silently_passing_or_hard_failing(cities, tax, profile, cfg):
    ex, warn = l5_filters.apply_filters(job(cities, tax, "Anand, Gujarat, India"), profile, cities, cfg)
    assert "city" not in {e["code"] for e in ex} and any("not in JobScout's city packs" in w for w in warn)
    assert "city" in {e["code"] for e in l5_filters.apply_filters(job(cities, tax, "Atlantis"), profile, cities, cfg)[0]}


def test_multi_office_posting_with_one_indian_city_still_passes(cities, tax, profile, cfg):
    ex, _ = l5_filters.apply_filters(job(cities, tax, "Ahmedabad, London, Singapore"), profile, cities, cfg)
    assert ex == []


# 6. "remote" in the body of a posting is usually about other people, not about this role
@pytest.mark.parametrize("desc", [
    "Communication: skills to collaborate with remote teams, management and external auditors",
    "We are not open to remote or travel candidates for this role",
    "Experience supporting global operations centres, offices and remote outposts",
    "You are comfortable working with geographically distributed teams and remote workers",
])
def test_remote_mentions_in_the_description_do_not_make_an_office_role_remote(cities, tax, desc):
    n = job(cities, tax, "Bengaluru", desc=desc)
    assert n["remote"] is False and n["work_mode"]["mode"] != "remote"


@pytest.mark.parametrize("loc,desc", [
    ("Remote", "Build things."), ("Remote (Worldwide)", "Build things."), ("", "This role is fully remote."),
    ("", "Work from home, flexible hours."), ("", "We are remote-first."),
])
def test_genuine_remote_is_still_detected(cities, tax, loc, desc):
    assert job(cities, tax, loc, company_city="", desc=desc)["remote"] is True


def test_hybrid_and_onsite_still_detected(cities, tax):
    assert job(cities, tax, "Ahmedabad", desc="Hybrid, 3 days in office.")["work_mode"] == {"mode": "hybrid", "office_days": 3}
    assert job(cities, tax, "Ahmedabad", desc="Work from office.")["work_mode"]["mode"] == "onsite"


# 7. bare "k" amounts: US retirement plans and vague earnings claims are not Indian pay
@pytest.mark.parametrize("text", ["4% matching in 401k / RRSP", "401(k) plan", "looking to earn up to 45K in their first year", "worth 20K"])
def test_bare_k_without_rupee_or_period_is_not_pay(text):
    assert parse_pay(text) == []


@pytest.mark.parametrize("text,monthly", [("₹15k per month", 15_000), ("Stipend 10k-15k", 15_000), ("salary 25k per month", 25_000)])
def test_indian_k_notation_still_parses(text, monthly):
    assert parse_pay(text)[0]["monthly_max"] == monthly
