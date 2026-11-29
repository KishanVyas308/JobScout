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


# 8. careers pages of small Ahmedabad software companies list openings as plain text cards (no JSON-LD)
from pathlib import Path
from jobscout.config import data_dir
from jobscout.sources import ADAPTERS

CAREERS = data_dir() / "fixtures" / "inputs" / "careers"
CO = {"careers_url": "https://careers.example/jobs", "city": "Ahmedabad", "name": "Acme Soft"}


def parse_page(name):
    return ADAPTERS["careers"].parse((CAREERS / name).read_text(), CO)


def test_text_cards_become_jobs_with_wrapped_titles_and_meta():
    jobs = [j for j in parse_page("cards_with_meta.html") if j.kind == "job"]
    assert [j.title for j in jobs] == ["Business Development Executive", "Java Developer", "Junior Python Developer"]
    assert "Experience: 2 - 5 Years" in jobs[1].description and jobs[2].location == "Gandhinagar"
    assert jobs[0].location == "Ahmedabad"                       # no location on the card: company city, flagged inferred downstream
    assert "Backend Engineer" not in {j.title for j in jobs}      # after the section ended, a stray heading is not an opening


def test_repeated_cards_are_deduplicated_and_bullet_meta_gives_the_location():
    jobs = [j for j in parse_page("cards_repeated_bullets.html") if j.kind == "job"]
    assert [j.title for j in jobs] == ["QA Automation Engineer", "Director of Product Management"]
    assert jobs[0].location == "Ahmedabad • Full-Time • On-site"
    assert "Introduce yourself" not in {j.title for j in jobs}


def test_testimonials_and_culture_sections_never_become_jobs():
    assert [j for j in parse_page("testimonials_only.html") if j.kind == "job"] == []


def test_extracted_jobs_flow_through_the_pipeline_with_experience_and_region(cities, tax, profile, cfg):
    jobs = {j.title: j for j in parse_page("cards_with_meta.html") + parse_page("cards_repeated_bullets.html") if j.kind == "job"}
    norm = lambda t: l3_normalise.normalise_job({"title": t, "location": jobs[t].location, "description": jobs[t].description}, CO, cities, tax)
    java, jr, us = norm("Java Developer"), norm("Junior Python Developer"), norm("Director of Product Management")
    assert java["exp"]["min"] == 2 and "experience" in {e["code"] for e in l5_filters.apply_filters(java, profile, cities, cfg)[0]}
    assert jr["exp"]["max"] == 1 and l5_filters.apply_filters(jr, profile, cities, cfg)[0] == []
    assert us["foreign_region"] and "region" in {e["code"] for e in l5_filters.apply_filters(us, profile, cities, cfg)[0]}


def test_json_ld_jobs_are_not_duplicated_by_text_extraction():
    html = ('<script type="application/ld+json">{"@type":"JobPosting","title":"Java Developer","identifier":{"value":"J1"},'
            '"jobLocation":{"address":{"addressLocality":"Surat"}}}</script><h2>Current Openings</h2><h3>Java Developer</h3><a>Apply</a>')
    jobs = [j for j in ADAPTERS["careers"].parse(html, CO) if j.kind == "job"]
    assert [j.title for j in jobs] == ["Java Developer"] and jobs[0].ext_id == "J1"


# 9. a software tool should not surface sales / finance / ops roles
@pytest.mark.parametrize("title", ["Business Development Executive", "Account Executive, SMB", "Accounts Payable Analyst",
                                   "Workplace Experience Manager", "Social Media, Customer Support Associate",
                                   "Sales Engineer", "Mechanical Engineer", "Director of Product Management"])
def test_non_software_roles_are_filtered_with_a_reason(cities, tax, profile, cfg, title):
    ex, _ = l5_filters.apply_filters(job(cities, tax, "Ahmedabad", title=title, desc="Experience: 1+ Years"), profile, cities, cfg)
    assert "not_software" in {e["code"] for e in ex}


def test_software_roles_and_odd_titles_with_real_skills_are_kept(cities, tax, profile, cfg):
    for title, desc in (("Java Developer", "0-1 yrs"), ("Member of Technical Staff", "0-1 yrs. Python and Django, REST APIs"),
                        ("QA Trainee", "Selenium"), ("Junior Python Developer", ""), ("Senior Engineer", "Python"),
                        ("Staff Engineer", ""),
                        ("Privacy & Civil Liberties Engineer - New Grad", "")):
        ex, _ = l5_filters.apply_filters(job(cities, tax, "Ahmedabad", title=title, desc=desc), profile, cities, cfg)
        assert "not_software" not in {e["code"] for e in ex}, title


def test_leads_and_the_off_switch_are_exempt(cities, tax, profile, cfg):
    n = job(cities, tax, "Ahmedabad", title="Walk-in drive (see careers page)")
    n["kind"] = "lead"
    assert "not_software" not in {e["code"] for e in l5_filters.apply_filters(n, profile, cities, cfg)[0]}
    cfg["filters"]["software_only"] = False
    assert "not_software" not in {e["code"] for e in l5_filters.apply_filters(job(cities, tax, "Ahmedabad", title="Account Executive"), profile, cities, cfg)[0]}
