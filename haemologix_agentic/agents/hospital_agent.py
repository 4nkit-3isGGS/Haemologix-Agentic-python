"""Hospital agent: shortage detection and urgency assessment for a single Alert.

Note: the original TS system's daily usage rate comes from historical consumption
tracking that is out of scope for this port (see README). Here it is estimated as a
constant of 2 units/day per blood type, which is a documented simplification, not a
literal port of hidden TS logic.
"""
from __future__ import annotations

import datetime as dt
import logging

from sqlalchemy import select

from haemologix_agentic.agents.db_utils import log_decision, publish_event
from haemologix_agentic.agents.state import GraphState
from haemologix_agentic.db.models import InventoryUnit
from haemologix_agentic.db.session import get_session
from haemologix_agentic.domain.urgency import (
    calculate_priority_score,
    calculate_urgency,
    days_of_stock_remaining,
    search_radius_km,
)
from haemologix_agentic.llm.client import call_llm_json

logger = logging.getLogger(__name__)

ASSUMED_DAILY_USAGE_UNITS = 2.0


def _current_stock(session, hospital_id: str, blood_type: str) -> int:
    now = dt.datetime.utcnow()
    stmt = select(InventoryUnit).where(
        InventoryUnit.hospitalId == hospital_id,
        InventoryUnit.bloodType == blood_type,
        InventoryUnit.reserved.is_(False),
        InventoryUnit.expiryDate > now,
    )
    return sum(row.units for row in session.execute(stmt).scalars())


def _llm_assess_urgency(blood_type: str, current_units: int, days_remaining: float, units_needed: int) -> dict | None:
    system = (
        "You are the hospital shortage assessment agent for a blood donation platform. "
        "Reply with a single JSON object only, no prose, with keys: "
        "urgency (one of critical, high, medium, low), confidence (0 to 1 float), reasoning (short string)."
    )
    user = (
        f"Blood type: {blood_type}\n"
        f"Current units in stock: {current_units}\n"
        f"Estimated days of stock remaining: {days_remaining:.2f}\n"
        f"Units needed for this request: {units_needed}\n"
        "Assess the urgency of this shortage."
    )
    result = call_llm_json(system, user)
    if not result.used_llm or result.parsed is None:
        return None
    parsed = result.parsed
    if parsed.get("urgency") not in ("critical", "high", "medium", "low"):
        logger.warning("LLM returned invalid urgency value %r, rejecting", parsed.get("urgency"))
        return None
    return parsed


def hospital_agent_node(state: GraphState) -> dict:
    with get_session() as session:
        current_units = _current_stock(session, state["hospital_id"], state["blood_type"])
        days_remaining = days_of_stock_remaining(current_units, ASSUMED_DAILY_USAGE_UNITS)
        algorithmic_urgency = calculate_urgency(days_remaining, current_units, state["blood_type"])

        llm_result = _llm_assess_urgency(state["blood_type"], current_units, days_remaining, state["units_needed"])
        used_llm = llm_result is not None
        urgency = llm_result["urgency"] if used_llm else algorithmic_urgency
        confidence = float(llm_result.get("confidence", 0.5)) if used_llm else 1.0
        reasoning = (
            llm_result.get("reasoning", "")
            if used_llm
            else f"algorithmic: {current_units} units, {days_remaining:.2f} days remaining"
        )

        priority_score = calculate_priority_score(urgency, state["blood_type"], days_remaining)
        radius = search_radius_km(urgency)

        event_id = publish_event(
            session,
            "shortage.request",
            {
                "alertId": state["alert_id"],
                "hospitalId": state["hospital_id"],
                "bloodType": state["blood_type"],
                "urgency": urgency,
                "currentUnits": current_units,
                "daysRemaining": days_remaining,
            },
            "hospital_agent",
        )
        log_decision(
            session,
            agent_type="hospital_agent",
            event_type="shortage.request",
            request_id=state["alert_id"],
            event_id=event_id,
            decision={
                "urgency": urgency,
                "algorithmic_urgency": algorithmic_urgency,
                "priority_score": priority_score,
                "search_radius_km": radius,
                "current_units": current_units,
                "days_remaining": days_remaining,
                "used_llm": used_llm,
                "reasoning": reasoning,
            },
            confidence=confidence,
        )

    return {
        "urgency": urgency,
        "priority_score": priority_score,
        "search_radius_km": float(radius),
        "hospital_event_id": event_id,
        "log": [f"hospital_agent: urgency={urgency} used_llm={used_llm}"],
    }
