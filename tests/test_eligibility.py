import datetime as dt

from haemologix_agentic.domain.eligibility import DonorEligibilityInput, check_eligibility

TODAY = dt.date(2026, 1, 1)


def _valid_donor(**overrides) -> DonorEligibilityInput:
    defaults = dict(
        status="APPROVED",
        date_of_birth=dt.date(1990, 1, 1),
        weight_kg=65.0,
        gender="male",
        last_donation=TODAY - dt.timedelta(days=150),
        never_donated=False,
        hemoglobin_g_dl=14.0,
        hiv_test="NEGATIVE",
        hepatitis_b_test="Negative",
        hepatitis_c_test="negative",
        syphilis_test="NEGATIVE",
        malaria_test="NEGATIVE",
        now=TODAY,
    )
    defaults.update(overrides)
    return DonorEligibilityInput(**defaults)


def test_valid_donor_is_eligible():
    eligible, reasons = check_eligibility(_valid_donor())
    assert eligible is True
    assert reasons == []


def test_not_approved_registration_is_ineligible():
    eligible, reasons = check_eligibility(_valid_donor(status="PENDING"))
    assert eligible is False
    assert "registration_not_approved" in reasons


def test_underage_donor_is_ineligible():
    eligible, reasons = check_eligibility(_valid_donor(date_of_birth=dt.date(2010, 1, 1)))
    assert eligible is False
    assert "age_out_of_range" in reasons


def test_over_65_donor_is_ineligible():
    eligible, reasons = check_eligibility(_valid_donor(date_of_birth=dt.date(1950, 1, 1)))
    assert eligible is False
    assert "age_out_of_range" in reasons


def test_underweight_donor_is_ineligible():
    eligible, reasons = check_eligibility(_valid_donor(weight_kg=45))
    assert eligible is False
    assert "weight_below_minimum" in reasons


def test_male_donation_interval_90_days():
    eligible, reasons = check_eligibility(
        _valid_donor(gender="male", last_donation=TODAY - dt.timedelta(days=89))
    )
    assert eligible is False
    assert "donation_interval_not_met" in reasons

    eligible, reasons = check_eligibility(
        _valid_donor(gender="male", last_donation=TODAY - dt.timedelta(days=90))
    )
    assert eligible is True


def test_female_donation_interval_120_days():
    eligible, reasons = check_eligibility(
        _valid_donor(gender="female", last_donation=TODAY - dt.timedelta(days=119))
    )
    assert eligible is False
    assert "donation_interval_not_met" in reasons

    eligible, reasons = check_eligibility(
        _valid_donor(gender="female", last_donation=TODAY - dt.timedelta(days=120))
    )
    assert eligible is True


def test_never_donated_skips_interval_check():
    eligible, reasons = check_eligibility(
        _valid_donor(never_donated=True, last_donation=None)
    )
    assert eligible is True


def test_hemoglobin_threshold_by_gender():
    eligible, reasons = check_eligibility(_valid_donor(gender="male", hemoglobin_g_dl=12.9))
    assert eligible is False
    assert "hemoglobin_below_minimum" in reasons

    eligible, reasons = check_eligibility(_valid_donor(gender="female", hemoglobin_g_dl=12.4))
    assert eligible is False
    assert "hemoglobin_below_minimum" in reasons

    eligible, reasons = check_eligibility(_valid_donor(gender="female", hemoglobin_g_dl=12.5))
    assert eligible is True


def test_any_positive_disease_test_is_ineligible():
    eligible, reasons = check_eligibility(_valid_donor(hiv_test="POSITIVE"))
    assert eligible is False
    assert "hiv_test_not_negative" in reasons


def test_multiple_failures_are_all_reported():
    eligible, reasons = check_eligibility(
        _valid_donor(status="REJECTED", weight_kg=40, hiv_test="POSITIVE")
    )
    assert eligible is False
    assert "registration_not_approved" in reasons
    assert "weight_below_minimum" in reasons
    assert "hiv_test_not_negative" in reasons
