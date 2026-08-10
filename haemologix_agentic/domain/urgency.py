"""Shortage urgency, priority score and search radius calculation for the hospital agent."""
from __future__ import annotations

from haemologix_agentic.domain.compatibility import COMMON_BLOOD_TYPES, RARE_BLOOD_TYPES

URGENCY_LEVELS = ("critical", "high", "medium", "low")

SEARCH_RADIUS_BY_URGENCY_KM: dict[str, int] = {
    "critical": 20,
    "high": 35,
    "medium": 50,
    "low": 75,
}


def days_of_stock_remaining(current_units: int, daily_usage: float) -> float:
    """Days of stock left. Guards against divide by zero for a hospital with no recorded usage."""
    if daily_usage <= 0:
        return float("inf") if current_units > 0 else 0.0
    return current_units / daily_usage


def calculate_urgency(days_remaining: float, current_units: int, blood_type: str) -> str:
    """Urgency level from days of stock remaining and blood type rarity.

    Rare types (O-, AB-) escalate to high urgency one day sooner than common types,
    since rare stock is much harder to replenish once it runs low.
    """
    is_rare = blood_type in RARE_BLOOD_TYPES
    if days_remaining < 1 or current_units == 0:
        return "critical"
    if days_remaining < 2 or (is_rare and days_remaining < 3):
        return "high"
    if days_remaining < 3:
        return "medium"
    return "low"


def _urgency_points(urgency: str) -> float:
    return {"critical": 40.0, "high": 30.0, "medium": 20.0, "low": 10.0}[urgency]


def _rarity_points(blood_type: str) -> float:
    if blood_type in RARE_BLOOD_TYPES:
        return 30.0
    if blood_type in COMMON_BLOOD_TYPES:
        return 5.0
    return 15.0


def _time_criticality_points(days_remaining: float) -> float:
    if days_remaining <= 0:
        return 30.0
    capped_days = min(days_remaining, 7.0)
    return max(0.0, 30.0 * (1 - capped_days / 7.0))


def calculate_priority_score(urgency: str, blood_type: str, days_remaining: float) -> float:
    """Priority score 0-100: 40 pts urgency, 30 pts rarity, 30 pts time criticality."""
    score = _urgency_points(urgency) + _rarity_points(blood_type) + _time_criticality_points(days_remaining)
    return round(min(100.0, max(0.0, score)), 2)


def search_radius_km(urgency: str) -> int:
    """Search radius in kilometers derived from urgency level."""
    return SEARCH_RADIUS_BY_URGENCY_KM[urgency]
