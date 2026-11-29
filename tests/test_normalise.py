"""Offline tests for every L3 normaliser: experience, pay, notice, eligibility, bond, city, stack."""
from __future__ import annotations

import pytest

from jobscout.layers.l3_normalise import (normalise_job, parse_bond, parse_eligibility, parse_experience,
                                          parse_notice_days, parse_pay, parse_work_mode)


# ------------------------------------------------------------ experience
@pytest.mark.parametrize("title,text,lo,hi,level", [
    ("Software Engineer", "0-1 yrs experience", 0, 1, "fresher"),
    ("Backend Developer", "3-5 years of experience in Java", 3, 5, "mid"),
    ("Senior Engineer", "5+ years", 5, None, "senior"),
    ("SDE-2", "", 2, 5, "mid"),
    ("SDE 1", "", 0, 2, "junior"),
    ("Software Trainee", "", 0, 1, "fresher"),
    ("GET - Software", "", 0, 1, "fresher"),
    ("Associate Software Engineer", "", 0, 2, "junior"),
    ("Junior Developer", "", 0, 2, "junior"),
    ("Python Intern", "", 0, 0, "intern"),
    ("Developer", "Freshers welcome", 0, 1, "fresher"),
    ("Engineering Manager", "", 8, None, "lead"),
])
def test_experience(title, text, lo, hi, level):
    e = parse_experience(title, text)
    assert (e["min"], e["max"], e["level"]) == (lo, hi, level)


def test_get_only_matches_in_title():
    # "GET" in a JD body is an HTTP verb, not "Graduate Engineer Trainee"
    assert parse_experience("Backend Developer", "Implement GET and POST endpoints")["level"] == "unknown"


def test_experience_unstated_is_none():
    e = parse_experience("Developer", "Build things")
    assert e["min"] is None and e["fresher_friendly"] is False


# ------------------------------------------------------------ pay
def _one(text, intern=False):
    out = parse_pay(text, intern)
    assert len(out) == 1, out
    return out[0]


def test_pay_lpa_range():
    p = _one("CTC 12-18 LPA")
    assert (p["annual_min"], p["annual_max"], p["kind"]) == (1_200_000, 1_800_000, "ctc")


def test_pay_lakh_per_month():
    p = _one("₹1.2L/month")
    assert p["annual_max"] == 1_440_000 and p["monthly_max"] == 120_000


def test_pay_indian_grouping_pa():
    assert _one("₹15,00,000 p.a.")["annual_max"] == 1_500_000


def test_stipend_is_separate_from_ctc():
    out = parse_pay("Stipend: ₹15,000 - 20,000 per month. Full-time CTC 4-5 LPA after conversion.")
    kinds = {p["kind"]: p for p in out}
    assert kinds["stipend"]["monthly_min"] == 15_000 and kinds["stipend"]["monthly_max"] == 20_000
    assert kinds["ctc"]["annual_max"] == 500_000


def test_pay_rs_per_month_and_k():
    assert _one("Rs. 25,000 per month")["annual_max"] == 300_000
    assert _one("10k-15k per month stipend")["monthly_max"] == 15_000


def test_pay_ignores_years_batches_percent_and_fees():
    assert parse_pay("3-5 yrs experience, 2025 batch, 60% throughout") == []
    assert parse_pay("A refundable registration fee of ₹1,500 is required") == []
    assert parse_pay("security deposit ₹15,000") == []


def test_pay_flags_variable_and_esop():
    p = _one("12 LPA fixed plus variable and ESOP")
    assert p["has_variable"] and p["has_esop"]


# ------------------------------------------------------------ notice
@pytest.mark.parametrize("text,days", [
    ("Immediate joiners preferred", 0),
    ("Immediate joiners preferred, 30 days notice max", 30),
    ("30 days max", 30),
    ("Notice period: 60 days", 60),
    ("notice period of 2 months", 60),
    ("no mention here", None),
])
def test_notice(text, days):
    assert parse_notice_days(text) == days


# ------------------------------------------------------------ eligibility
def test_eligibility_batches_slash_and_range():
    assert parse_eligibility("Open to 2024/2025 batch")["batches"] == [2024, 2025]
    assert parse_eligibility("2023-2025 passouts")["batches"] == [2023, 2024, 2025]
    assert parse_eligibility("graduating in 2026")["batches"] == [2026]


def test_eligibility_percent_cgpa_degrees_backlogs():
    e = parse_eligibility("BE/BTech, MCA or BCA. 60% throughout. Minimum 7.0 CGPA. No active backlogs.")
    assert e["min_percent"] == 60 and e["min_cgpa"] == 7.0 and e["no_backlogs"]
    assert {"btech", "mca", "bca"} <= set(e["degrees"])


def test_eligibility_english_word_be_is_not_a_degree():
    assert "btech" not in parse_eligibility("You will be working with a great team")["degrees"]


# ------------------------------------------------------------ bond
def test_bond_months_and_negation():
    b = parse_bond("2 year service agreement. 3 months training.")
    assert b["has_bond"] and b["bond_months"] == 24 and b["training_months"] == 3
    assert parse_bond("No bond. Growth guaranteed.")["has_bond"] is False
    assert parse_bond("Bond of 18 months")["bond_months"] == 18


# ------------------------------------------------------------ work mode
def test_work_mode():
    assert parse_work_mode("Hybrid, 3 days in office")["office_days"] == 3
    assert parse_work_mode("Work from home")["mode"] == "remote"
    assert parse_work_mode("Work from office")["mode"] == "onsite"


# ------------------------------------------------------------ cities
def test_city_aliases_and_multi_city(cities):
    assert cities.resolve("Bengaluru / Pune / Hyderabad")["cities"] == ["Bengaluru", "Pune", "Hyderabad"]
    assert cities.resolve("Bangalore")["cities"] == ["Bengaluru"]
    assert cities.resolve("Gurgaon")["cities"] == ["Gurugram"]
    assert cities.resolve("Pimpri-Chinchwad")["cities"] == ["Pune"]
    assert cities.resolve("Navi Mumbai")["cities"] == ["Mumbai"]
    assert cities.resolve("Ahmedabad, Gujarat, India")["cities"] == ["Ahmedabad"]


def test_micro_markets_and_remote(cities):
    r = cities.resolve("SG Highway, Ahmedabad")
    assert r["cities"] == ["Ahmedabad"] and r["micro_markets"] == ["SG Highway"]
    assert cities.resolve("GIFT City")["cities"] == ["Gandhinagar"]
    assert cities.resolve("Remote")["remote"] is True


def test_tiers_follow_the_profile(cities, profile):
    assert cities.tier("Ahmedabad", profile) == "A"
    assert cities.tier("Gandhinagar", profile) == "A"      # same commute cluster as home
    assert cities.tier("Vadodara", profile) == "B"
    assert cities.tier("Bengaluru", profile) == "C"
    assert cities.tier("Jaipur", profile) is None


# ------------------------------------------------------------ stack
def test_skill_aliases_and_boundaries(tax):
    got = tax.extract("We use React.js, ReactJS, Node js, PostgreSQL and JavaScript. Also Spring Boot.")
    assert {"React", "Node.js", "PostgreSQL", "JavaScript", "Spring Boot"} <= set(got)
    assert "Java" not in got                       # "JavaScript" must not match Java
    assert "Go" not in tax.extract("Let's go build things")
    assert "Go" in tax.extract("Experience with Golang")
    assert tax.canon("reactjs") == "React"


def test_role_family(tax):
    assert tax.role_family("QA Automation Trainee") == "qa"
    assert tax.role_family("Full Stack Engineer") == "fullstack"
    assert tax.role_family("Android Developer") == "mobile"
    assert tax.role_family("Junior PHP Developer") == "backend"


# ------------------------------------------------------------ whole job
def test_normalise_job_end_to_end(cities, tax):
    n = normalise_job({"title": "Associate Software Engineer", "location": "SG Highway, Ahmedabad",
                       "description": "0-1 yrs. Python, Django. Stipend ₹20,000 per month. 2025 and 2026 batch. No bond."},
                      {"name": "X", "type": "product"}, cities, tax)
    assert n["cities"] == ["Ahmedabad"] and n["stipend"]["monthly_max"] == 20_000
    assert n["eligibility"]["batches"] == [2025, 2026] and n["bond"]["has_bond"] is False
    assert {"Python", "Django"} <= set(n["skills"]) and n["role_family"] == "software"
