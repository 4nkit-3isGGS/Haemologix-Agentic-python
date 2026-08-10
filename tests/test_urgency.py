from haemologix_agentic.domain.urgency import (
    calculate_priority_score,
    calculate_urgency,
    days_of_stock_remaining,
    search_radius_km,
)


def test_zero_units_is_always_critical():
    assert calculate_urgency(days_remaining=5, current_units=0, blood_type="O+") == "critical"


def test_less_than_one_day_is_critical():
    assert calculate_urgency(days_remaining=0.5, current_units=3, blood_type="O+") == "critical"


def test_common_type_high_at_two_days():
    assert calculate_urgency(days_remaining=1.5, current_units=5, blood_type="O+") == "high"


def test_rare_type_escalates_to_high_sooner():
    assert calculate_urgency(days_remaining=2.5, current_units=5, blood_type="O-") == "high"
    assert calculate_urgency(days_remaining=2.5, current_units=5, blood_type="O+") == "medium"


def test_medium_at_three_days():
    assert calculate_urgency(days_remaining=2.9, current_units=5, blood_type="O+") == "medium"


def test_low_when_plenty_of_stock():
    assert calculate_urgency(days_remaining=10, current_units=20, blood_type="O+") == "low"


def test_priority_score_critical_rare_type_scores_high():
    score = calculate_priority_score("critical", "O-", days_remaining=0)
    assert score >= 90


def test_priority_score_low_common_type_scores_low():
    score = calculate_priority_score("low", "O+", days_remaining=10)
    assert score <= 30


def test_priority_score_is_bounded():
    assert 0 <= calculate_priority_score("critical", "O-", days_remaining=0) <= 100
    assert 0 <= calculate_priority_score("low", "O+", days_remaining=100) <= 100


def test_search_radius_scales_with_urgency():
    assert search_radius_km("critical") < search_radius_km("high") < search_radius_km("medium") < search_radius_km("low")


def test_days_of_stock_remaining_zero_usage_with_stock_is_infinite():
    assert days_of_stock_remaining(current_units=10, daily_usage=0) == float("inf")


def test_days_of_stock_remaining_zero_usage_no_stock_is_zero():
    assert days_of_stock_remaining(current_units=0, daily_usage=0) == 0.0


def test_days_of_stock_remaining_normal_case():
    assert days_of_stock_remaining(current_units=10, daily_usage=2) == 5.0
