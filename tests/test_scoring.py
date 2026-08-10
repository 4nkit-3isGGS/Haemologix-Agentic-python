import pytest

from haemologix_agentic.domain.scoring import (
    coordinator_health_score,
    distance_score,
    estimate_eta_minutes,
    eta_score,
    expiry_score,
    feasibility_score,
    health_score,
    history_score,
    inventory_composite_score,
    match_composite_score,
    match_distance_score,
    proximity_score,
    quantity_score,
    reliability_score,
    responsiveness_score,
    time_of_day_score,
)


def test_distance_score_max_at_zero_distance():
    assert distance_score(0, 50) == 100.0


def test_distance_score_zero_at_max_radius():
    assert distance_score(50, 50) == 0.0


def test_distance_score_never_negative_beyond_radius():
    assert distance_score(500, 50) == 0.0


@pytest.mark.parametrize(
    "days,expected",
    [(None, 100.0), (30, 0.0), (90, 100.0), (180, 100.0), (200, 80.0), (365, 80.0), (500, 60.0), (730, 60.0), (900, 40.0)],
)
def test_history_score_tiers(days, expected):
    assert history_score(days) == expected


def test_responsiveness_score_new_donor_is_neutral():
    assert responsiveness_score(0, 0, None) == 50.0


def test_responsiveness_score_perfect_fast_donor():
    score = responsiveness_score(total_alerts_received=10, accepted_count=10, avg_response_time_minutes=0)
    assert score == 100.0


def test_responsiveness_score_slow_donor_gets_no_speed_bonus():
    score = responsiveness_score(total_alerts_received=10, accepted_count=10, avg_response_time_minutes=600)
    assert score == 70.0


def test_time_of_day_critical_always_100():
    assert time_of_day_score(3, "critical") == 100.0


def test_time_of_day_best_window():
    assert time_of_day_score(10, "medium") == 100.0
    assert time_of_day_score(15, "medium") == 100.0


def test_time_of_day_acceptable_window():
    assert time_of_day_score(12, "medium") == 80.0
    assert time_of_day_score(18, "medium") == 80.0


def test_time_of_day_poor_window():
    assert time_of_day_score(2, "medium") == 40.0


def test_health_score_best_case():
    score = health_score(hemoglobin_g_dl=15, bmi=22, recent_vaccinations=False, on_medications=False)
    assert score == 40 + 30 + 15 + 15


def test_health_score_worst_case():
    score = health_score(hemoglobin_g_dl=10, bmi=35, recent_vaccinations=True, on_medications=True)
    assert score == 24 + 18 + 10 + 12


def test_eta_score_bounds():
    assert eta_score(0) == 100.0
    assert eta_score(120) == 0.0
    assert eta_score(240) == 0.0


def test_estimate_eta_minutes_includes_buffer():
    assert estimate_eta_minutes(0) == 25
    assert estimate_eta_minutes(40) == 85


def test_match_distance_score():
    assert match_distance_score(0) == 100.0
    assert match_distance_score(50) == 0.0


def test_reliability_score_scales_0_to_1():
    assert reliability_score(1.0) == 100.0
    assert reliability_score(0.0) == 0.0
    assert reliability_score(0.5) == 50.0


def test_coordinator_health_score_thresholds():
    assert coordinator_health_score(None, "male") == 70.0
    assert coordinator_health_score(13.0, "male") == 100.0
    assert coordinator_health_score(12.9, "male") == 80.0
    assert coordinator_health_score(12.5, "female") == 100.0


def test_match_composite_score_returns_score_and_eta():
    score, eta_minutes = match_composite_score(
        distance_km=10, historical_completion_rate=0.9, hemoglobin_g_dl=14, gender="male"
    )
    assert 0 <= score <= 100
    assert eta_minutes > 0


def test_proximity_score_bounds():
    assert proximity_score(0) == 100.0
    assert proximity_score(200) == 0.0


def test_expiry_score_prefers_soonest_fifo():
    assert expiry_score(5) == 100.0
    assert expiry_score(20) == 80.0
    assert expiry_score(40) == 60.0
    assert expiry_score(100) == 40.0


def test_feasibility_score_tiers():
    assert feasibility_score(False, False) == 50.0
    assert feasibility_score(True, False) == 70.0
    assert feasibility_score(False, True) == 70.0
    assert feasibility_score(True, True) == 100.0


def test_quantity_score_with_no_surplus_scales_with_need():
    assert quantity_score(units_available=0, units_needed=5) == 0.0


def test_inventory_composite_score_in_range():
    score = inventory_composite_score(
        distance_km=20,
        days_to_expiry=10,
        units_available=8,
        units_needed=3,
        network_participation_agreement=True,
        cold_storage_facility=True,
    )
    assert 0 <= score <= 100
