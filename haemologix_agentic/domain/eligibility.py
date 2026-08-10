"""Donor medical eligibility check, ported from the TS donor agent's screening rules."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass


@dataclass
class DonorEligibilityInput:
    status: str
    date_of_birth: dt.date
    weight_kg: float
    gender: str
    last_donation: dt.date | None
    never_donated: bool
    hemoglobin_g_dl: float
    hiv_test: str
    hepatitis_b_test: str
    hepatitis_c_test: str
    syphilis_test: str
    malaria_test: str
    now: dt.date | None = None


def _age_years(dob: dt.date, now: dt.date) -> int:
    years = now.year - dob.year
    if (now.month, now.day) < (dob.month, dob.day):
        years -= 1
    return years


def check_eligibility(d: DonorEligibilityInput) -> tuple[bool, list[str]]:
    """Returns (is_eligible, reasons). Reasons lists every rule the donor failed, not just the first."""
    now = d.now or dt.date.today()
    reasons: list[str] = []

    if d.status != "APPROVED":
        reasons.append("registration_not_approved")

    age = _age_years(d.date_of_birth, now)
    if age < 18 or age > 65:
        reasons.append("age_out_of_range")

    if d.weight_kg < 50:
        reasons.append("weight_below_minimum")

    is_female = d.gender.strip().lower() in ("female", "f")
    min_gap_days = 120 if is_female else 90
    if not d.never_donated and d.last_donation is not None:
        days_since = (now - d.last_donation).days
        if days_since < min_gap_days:
            reasons.append("donation_interval_not_met")

    min_hemoglobin = 12.5 if is_female else 13.0
    if d.hemoglobin_g_dl < min_hemoglobin:
        reasons.append("hemoglobin_below_minimum")

    for name, value in (
        ("hiv", d.hiv_test),
        ("hepatitis_b", d.hepatitis_b_test),
        ("hepatitis_c", d.hepatitis_c_test),
        ("syphilis", d.syphilis_test),
        ("malaria", d.malaria_test),
    ):
        if value.strip().upper() != "NEGATIVE":
            reasons.append(f"{name}_test_not_negative")

    return len(reasons) == 0, reasons
