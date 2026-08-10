"""Inventory agent: searches the hospital/blood bank network for a compatible unit.

This node can be reached from two different edges (donor agent's dual sourcing
strategy, and the coordinator's no-acceptance timeout). The inventory_already_ran
guard prevents it from reserving a unit twice if both paths fire in the same run.
"""
from __future__ import annotations

import datetime as dt
import logging

from sqlalchemy import select

from haemologix_agentic.agents.db_utils import log_decision, new_id, publish_event
from haemologix_agentic.agents.state import GraphState
from haemologix_agentic.config import settings
from haemologix_agentic.db.models import HospitalRegistration, InventoryUnit, TransportRequest
from haemologix_agentic.db.session import get_session
from haemologix_agentic.domain.compatibility import compatible_donors
from haemologix_agentic.domain.geo import haversine_km
from haemologix_agentic.domain.scoring import inventory_composite_score
from haemologix_agentic.llm.client import call_llm_json

logger = logging.getLogger(__name__)

MIN_DAYS_TO_EXPIRY = 7


def _find_candidate_units(session, state: GraphState) -> list[dict]:
    compatible_types = compatible_donors(state["blood_type"])
    now = dt.datetime.utcnow()
    expiry_cutoff = now + dt.timedelta(days=MIN_DAYS_TO_EXPIRY)

    stmt = select(InventoryUnit).where(
        InventoryUnit.hospitalId != state["hospital_id"],
        InventoryUnit.bloodType.in_(compatible_types),
        InventoryUnit.units > 0,
        InventoryUnit.reserved.is_(False),
        InventoryUnit.expiryDate > expiry_cutoff,
    )
    units = session.execute(stmt).scalars().all()

    candidates = []
    for unit in units:
        hospital = session.get(HospitalRegistration, unit.hospitalId)
        if hospital is None or hospital.latitude is None or hospital.longitude is None:
            continue
        try:
            lat, lon = float(hospital.latitude), float(hospital.longitude)
        except ValueError:
            continue
        distance = haversine_km(state["hospital_lat"], state["hospital_lon"], lat, lon)
        days_to_expiry = (unit.expiryDate - now).days
        score = inventory_composite_score(
            distance_km=distance,
            days_to_expiry=days_to_expiry,
            units_available=unit.units,
            units_needed=state["units_needed"],
            network_participation_agreement=bool(hospital.networkParticipationAgreement),
            cold_storage_facility=bool(hospital.coldStorageFacility),
        )
        candidates.append(
            {
                "unit_id": unit.id,
                "hospital_id": unit.hospitalId,
                "distance_km": round(distance, 2),
                "days_to_expiry": days_to_expiry,
                "units_available": unit.units,
                "score": score,
            }
        )
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def _llm_pick(candidates: list[dict], urgency: str, units_needed: int) -> dict | None:
    system = (
        "You are the inventory sourcing agent for a blood donation platform. Pick the best "
        "candidate unit considering urgency, distance/time, expiry (prefer first in first out), "
        "and network reliability. Reply with a single JSON object only, no prose, with keys: "
        "selected_unit_id (string), confidence (0 to 1 float), reasoning (short string)."
    )
    user = f"Urgency: {urgency}\nUnits needed: {units_needed}\nCandidates: {candidates}\n"
    result = call_llm_json(system, user)
    if not result.used_llm or result.parsed is None:
        return None
    parsed = result.parsed
    if "selected_unit_id" not in parsed:
        return None
    return parsed


def inventory_agent_node(state: GraphState) -> dict:
    if state.get("inventory_already_ran"):
        return {}

    with get_session() as session:
        candidates = _find_candidate_units(session, state)

        if not candidates:
            decision = {
                "outcome": "no_source_found",
                "used_llm": False,
                "self_correction_triggered": False,
                "reasoning": "no compatible, unreserved, non-expiring inventory unit found in the network",
                "confidence": 1.0,
            }
            log_decision(
                session,
                agent_type="inventory_agent",
                event_type="inventory.no_match",
                request_id=state["alert_id"],
                decision=decision,
                confidence=1.0,
            )
            return {
                "inventory_decision": decision,
                "inventory_already_ran": True,
                "log": ["inventory_agent: no source found"],
            }

        candidate_ids = {c["unit_id"] for c in candidates}
        llm_pick = _llm_pick(candidates, state["urgency"], state["units_needed"])

        self_correction_triggered = False
        rejection_reason = None
        if llm_pick is not None:
            selected = llm_pick.get("selected_unit_id")
            confidence = float(llm_pick.get("confidence", 0.0))
            if selected not in candidate_ids:
                self_correction_triggered = True
                rejection_reason = f"llm selected unit_id {selected!r} not in candidate list"
            elif confidence < settings.llm_confidence_threshold:
                self_correction_triggered = True
                rejection_reason = f"llm confidence {confidence} below threshold"

        if llm_pick is not None and not self_correction_triggered:
            chosen_unit_id = llm_pick["selected_unit_id"]
            confidence = float(llm_pick.get("confidence", 0.0))
            reasoning = llm_pick.get("reasoning", "")
            used_llm = True
        else:
            best = candidates[0]
            chosen_unit_id = best["unit_id"]
            confidence = 1.0
            reasoning = f"algorithmic: highest score {best['score']}"
            used_llm = False
            if self_correction_triggered:
                logger.warning("Rejecting LLM inventory pick: %s", rejection_reason)

        chosen = next(c for c in candidates if c["unit_id"] == chosen_unit_id)

        unit = session.get(InventoryUnit, chosen_unit_id)
        unit.reserved = True
        unit.reservedFor = state["alert_id"]

        transport_units = min(unit.units, state["units_needed"])
        transport = TransportRequest(
            id=new_id(),
            fromHospitalId=chosen["hospital_id"],
            toHospitalId=state["hospital_id"],
            bloodType=state["blood_type"],
            units=transport_units,
            status="PENDING",
            transportMethod="ground",
        )
        session.add(transport)
        session.flush()

        event_id = publish_event(
            session,
            "inventory.match",
            {
                "alertId": state["alert_id"],
                "unitId": chosen_unit_id,
                "hospitalId": chosen["hospital_id"],
                "transportRequestId": transport.id,
            },
            "inventory_agent",
        )

        decision = {
            "outcome": "reserved",
            "selected_unit_id": chosen_unit_id,
            "selected_hospital_id": chosen["hospital_id"],
            "transport_request_id": transport.id,
            "used_llm": used_llm,
            "self_correction_triggered": self_correction_triggered,
            "confidence": confidence,
            "reasoning": reasoning,
            "candidate_count": len(candidates),
        }
        if self_correction_triggered:
            decision["rejection_reason"] = rejection_reason

        log_decision(
            session,
            agent_type="inventory_agent",
            event_type="inventory.match",
            request_id=state["alert_id"],
            event_id=event_id,
            decision=decision,
            confidence=confidence,
        )

    return {
        "inventory_decision": decision,
        "inventory_already_ran": True,
        "log": [f"inventory_agent: outcome={decision['outcome']} used_llm={decision.get('used_llm')}"],
    }
