"""Scoring functions for donor ranking, coordinator match selection and inventory source selection.

Every function here is pure (no I/O) so it can be unit tested without the database.
"""
from __future__ import annotations

import math

# ---------------------------------------------------------------------------
# Donor scoring (used by the donor agent to rank candidates before notifying)
# ---------------------------------------------------------------------------

DONOR_WEIGHTS = {
    "distance": 0.30,
    "history": 0.25,
    "responsiveness": 0.25,
    "time_of_day": 0.10,
    "health": 0.10,
}


def distance_score(distance_km: float, max_radius_km: float) -> float:
    if max_radius_km <= 0:
        return 0.0
    return max(0.0, 100.0 - (distance_km / max_radius_km) * 100.0)


def history_score(days_since_last_donation: int | None) -> float:
    """Rewards donors in the 90-180 day sweet spot: recovered but still recently active."""
    if days_since_last_donation is None:
        return 100.0
    d = days_since_last_donation
    if d < 90:
        return 0.0
    if d <= 180:
        return 100.0
    if d <= 365:
        return 80.0
    if d <= 730:
        return 60.0
    return 40.0


def responsiveness_score(
    total_alerts_received: int,
    accepted_count: int,
    avg_response_time_minutes: float | None,
) -> float:
    """New donors with no alert history get a neutral score rather than being penalized."""
    if total_alerts_received == 0:
        return 50.0
    accept_component = (accepted_count / total_alerts_received) * 70.0
    speed_minutes = avg_response_time_minutes if avg_response_time_minutes is not None else 300.0
    speed_bonus = max(0.0, min(30.0, 30.0 - speed_minutes / 10.0))
    return accept_component + speed_bonus


def time_of_day_score(hour_24: int, urgency: str) -> float:
    """Critical requests ignore time of day: a critical shortage doesn't wait for business hours."""
    if urgency == "critical":
        return 100.0
    if (9 <= hour_24 < 11) or (14 <= hour_24 < 17):
        return 100.0
    if (11 <= hour_24 < 14) or (17 <= hour_24 < 20):
        return 80.0
    return 40.0


def health_score(
    hemoglobin_g_dl: float,
    bmi: float,
    recent_vaccinations: bool,
    on_medications: bool,
) -> float:
    if hemoglobin_g_dl > 14:
        hb_points = 40.0
    elif hemoglobin_g_dl >= 13:
        hb_points = 32.0
    else:
        hb_points = 24.0

    if 18.5 <= bmi <= 24.9:
        bmi_points = 30.0
    elif 25.0 <= bmi <= 29.9:
        bmi_points = 24.0
    else:
        bmi_points = 18.0

    vaccination_points = 10.0 if recent_vaccinations else 15.0
    medication_points = 12.0 if on_medications else 15.0

    return hb_points + bmi_points + vaccination_points + medication_points


def donor_composite_score(
    distance_km: float,
    max_radius_km: float,
    days_since_last_donation: int | None,
    total_alerts_received: int,
    accepted_count: int,
    avg_response_time_minutes: float | None,
    hour_24: int,
    urgency: str,
    hemoglobin_g_dl: float,
    bmi: float,
    recent_vaccinations: bool,
    on_medications: bool,
) -> float:
    d = distance_score(distance_km, max_radius_km)
    h = history_score(days_since_last_donation)
    r = responsiveness_score(total_alerts_received, accepted_count, avg_response_time_minutes)
    t = time_of_day_score(hour_24, urgency)
    he = health_score(hemoglobin_g_dl, bmi, recent_vaccinations, on_medications)
    return round(
        d * DONOR_WEIGHTS["distance"]
        + h * DONOR_WEIGHTS["history"]
        + r * DONOR_WEIGHTS["responsiveness"]
        + t * DONOR_WEIGHTS["time_of_day"]
        + he * DONOR_WEIGHTS["health"],
        2,
    )


# ---------------------------------------------------------------------------
# Coordinator match scoring (used to rank donors who already accepted)
# ---------------------------------------------------------------------------

MATCH_WEIGHTS = {"eta": 0.40, "distance": 0.30, "reliability": 0.20, "health": 0.10}


def estimate_eta_minutes(distance_km: float, average_speed_kmh: float = 40.0, buffer_minutes: float = 25.0) -> int:
    return math.ceil((distance_km / average_speed_kmh) * 60 + buffer_minutes)


def eta_score(eta_minutes: float) -> float:
    return max(0.0, 100.0 - (eta_minutes / 120.0) * 100.0)


def match_distance_score(distance_km: float) -> float:
    return max(0.0, 100.0 - (distance_km / 50.0) * 100.0)


def reliability_score(historical_completion_rate: float) -> float:
    """historical_completion_rate is 0..1. A donor with no history defaults to a neutral 0.7 upstream."""
    return max(0.0, min(1.0, historical_completion_rate)) * 100.0


def coordinator_health_score(hemoglobin_g_dl: float | None, gender: str) -> float:
    if hemoglobin_g_dl is None:
        return 70.0
    is_female = gender.strip().lower() in ("female", "f")
    threshold = 12.5 if is_female else 13.0
    return 100.0 if hemoglobin_g_dl >= threshold else 80.0


def match_composite_score(
    distance_km: float,
    historical_completion_rate: float,
    hemoglobin_g_dl: float | None,
    gender: str,
) -> tuple[float, int]:
    """Returns (composite match score, estimated eta minutes)."""
    eta_min = estimate_eta_minutes(distance_km)
    e = eta_score(eta_min)
    dist = match_distance_score(distance_km)
    rel = reliability_score(historical_completion_rate)
    he = coordinator_health_score(hemoglobin_g_dl, gender)
    score = (
        e * MATCH_WEIGHTS["eta"]
        + dist * MATCH_WEIGHTS["distance"]
        + rel * MATCH_WEIGHTS["reliability"]
        + he * MATCH_WEIGHTS["health"]
    )
    return round(score, 2), eta_min


# ---------------------------------------------------------------------------
# Inventory unit scoring (used by the inventory agent)
# ---------------------------------------------------------------------------

INVENTORY_WEIGHTS = {"proximity": 0.40, "expiry": 0.30, "quantity": 0.20, "feasibility": 0.10}


def proximity_score(distance_km: float) -> float:
    return max(0.0, 100.0 - (distance_km / 200.0) * 100.0)


def expiry_score(days_to_expiry: float) -> float:
    """Favors units expiring soonest, first in first out, so nothing is wasted."""
    if days_to_expiry <= 14:
        return 100.0
    if days_to_expiry <= 30:
        return 80.0
    if days_to_expiry <= 45:
        return 60.0
    return 40.0


def quantity_score(units_available: int, units_needed: int, daily_usage_buffer_units: int = 0) -> float:
    """Rewards hospitals with real surplus above a 3 day operating buffer, not just raw unit count."""
    buffer_units = daily_usage_buffer_units * 3
    surplus = units_available - buffer_units
    if surplus <= 0:
        return max(0.0, (units_available / max(units_needed, 1)) * 40.0)
    ratio = min(surplus / max(units_needed, 1), 2.0)
    return min(100.0, 50.0 + ratio * 25.0)


def feasibility_score(network_participation_agreement: bool, cold_storage_facility: bool) -> float:
    if network_participation_agreement and cold_storage_facility:
        return 100.0
    if network_participation_agreement or cold_storage_facility:
        return 70.0
    return 50.0


def inventory_composite_score(
    distance_km: float,
    days_to_expiry: float,
    units_available: int,
    units_needed: int,
    network_participation_agreement: bool,
    cold_storage_facility: bool,
) -> float:
    p = proximity_score(distance_km)
    e = expiry_score(days_to_expiry)
    q = quantity_score(units_available, units_needed)
    f = feasibility_score(network_participation_agreement, cold_storage_facility)
    return round(
        p * INVENTORY_WEIGHTS["proximity"]
        + e * INVENTORY_WEIGHTS["expiry"]
        + q * INVENTORY_WEIGHTS["quantity"]
        + f * INVENTORY_WEIGHTS["feasibility"],
        2,
    )
