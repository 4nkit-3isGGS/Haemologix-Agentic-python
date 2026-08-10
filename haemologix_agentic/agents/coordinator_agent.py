"""Coordinator agent: selects one donor from those who accepted, or routes to inventory on timeout.

COORDINATOR_TIMEOUT_SECONDS is kept as a config value that would gate a real polling
loop against live donor responses in production. In this offline demo the simulated
responses are already generated before this node runs, so the timeout condition
collapses to "zero donors accepted", which is the same terminal state a real timeout
would produce. This intentionally replaces the TS system's handleNoResponseTimeout
manual re-check with a single conditional graph edge, see graph.py.
"""
from __future__ import annotations

import logging

from sqlalchemy import select

from haemologix_agentic.agents.db_utils import log_decision
from haemologix_agentic.agents.state import GraphState
from haemologix_agentic.config import settings
from haemologix_agentic.db.models import Donor, DonorProfile, DonorResponseHistory
from haemologix_agentic.db.session import get_session
from haemologix_agentic.domain.scoring import match_composite_score
from haemologix_agentic.llm.client import call_llm_json

logger = logging.getLogger(__name__)


def _build_candidates(session, alert_id: str, accepted_donor_ids: list[str]) -> list[dict]:
    candidates = []
    for donor_id in accepted_donor_ids:
        history_row = session.execute(
            select(DonorResponseHistory)
            .where(DonorResponseHistory.donorId == donor_id, DonorResponseHistory.requestId == alert_id)
            .order_by(DonorResponseHistory.createdAt.desc())
        ).scalars().first()
        donor = session.get(Donor, donor_id)
        if history_row is None or donor is None or history_row.distance is None:
            continue
        profile = session.execute(
            select(DonorProfile).where(DonorProfile.donorId == donor_id)
        ).scalars().first()

        all_history = session.execute(
            select(DonorResponseHistory).where(DonorResponseHistory.donorId == donor_id)
        ).scalars().all()
        total = len(all_history)
        completed = sum(1 for r in all_history if r.status == "accepted" and not r.noShow)
        completion_rate = completed / total if total else 0.7

        score, eta_minutes = match_composite_score(
            distance_km=history_row.distance,
            historical_completion_rate=completion_rate,
            hemoglobin_g_dl=float(profile.hemoglobin) if profile and profile.hemoglobin else None,
            gender=donor.gender,
        )
        candidates.append(
            {
                "donor_id": donor_id,
                "distance_km": history_row.distance,
                "eta_minutes": eta_minutes,
                "match_score": score,
                "completion_rate": completion_rate,
            }
        )
    candidates.sort(key=lambda c: c["match_score"], reverse=True)
    return candidates


def _algorithmic_pick(candidates: list[dict]) -> dict:
    best = candidates[0]
    return {
        "selected_donor_id": best["donor_id"],
        "confidence": 1.0,
        "reasoning": f"algorithmic: highest match_score {best['match_score']}",
        "used_llm": False,
        "self_correction_triggered": False,
    }


def _llm_pick(candidates: list[dict], urgency: str) -> dict | None:
    system = (
        "You are the coordinator agent for a blood donation platform, selecting one donor from "
        "those who already accepted a notification. Weigh urgency, reliability, and distance/time "
        "tradeoffs holistically, do not just pick the highest score if another candidate is a "
        "meaningfully better real-world tradeoff. Reply with a single JSON object only, no prose, "
        "with keys: selected_donor_id (string), confidence (0 to 1 float), reasoning (short string)."
    )
    user = f"Urgency: {urgency}\nCandidates: {candidates}\n"
    result = call_llm_json(system, user)
    if not result.used_llm or result.parsed is None:
        return None
    parsed = result.parsed
    if "selected_donor_id" not in parsed or "confidence" not in parsed:
        return None
    return parsed


def coordinator_agent_node(state: GraphState) -> dict:
    accepted_ids = state.get("accepted_donor_ids", [])

    if not accepted_ids:
        decision = {
            "outcome": "no_acceptance_timeout",
            "reasoning": "no donors accepted within the coordinator timeout window",
            "used_llm": False,
            "self_correction_triggered": False,
            "confidence": 1.0,
            "timeout_seconds": settings.coordinator_timeout_seconds,
        }
        with get_session() as session:
            log_decision(
                session,
                agent_type="coordinator_agent",
                event_type="coordinator.timeout",
                request_id=state["alert_id"],
                decision=decision,
                confidence=1.0,
            )
        return {
            "coordinator_decision": decision,
            "log": ["coordinator_agent: no acceptances, routing to inventory_agent"],
        }

    with get_session() as session:
        candidates = _build_candidates(session, state["alert_id"], accepted_ids)

        if not candidates:
            decision = {
                "outcome": "no_acceptance_timeout",
                "reasoning": "accepted donor rows exist but none had usable distance/profile data",
                "used_llm": False,
                "self_correction_triggered": False,
                "confidence": 1.0,
            }
            log_decision(
                session,
                agent_type="coordinator_agent",
                event_type="coordinator.timeout",
                request_id=state["alert_id"],
                decision=decision,
                confidence=1.0,
            )
            return {"coordinator_decision": decision, "log": ["coordinator_agent: no usable candidates"]}

        candidate_ids = {c["donor_id"] for c in candidates}
        llm_pick = _llm_pick(candidates, state["urgency"])

        self_correction_triggered = False
        rejection_reason = None
        if llm_pick is not None:
            selected = llm_pick.get("selected_donor_id")
            confidence = float(llm_pick.get("confidence", 0.0))
            if selected not in candidate_ids:
                self_correction_triggered = True
                rejection_reason = f"llm selected donor_id {selected!r} not in candidate list"
            elif confidence < settings.llm_confidence_threshold:
                self_correction_triggered = True
                rejection_reason = f"llm confidence {confidence} below threshold {settings.llm_confidence_threshold}"

        if llm_pick is not None and not self_correction_triggered:
            decision = {
                "outcome": "selected",
                "selected_donor_id": llm_pick["selected_donor_id"],
                "confidence": float(llm_pick.get("confidence", 0.0)),
                "reasoning": llm_pick.get("reasoning", ""),
                "used_llm": True,
                "self_correction_triggered": False,
            }
        else:
            fallback = _algorithmic_pick(candidates)
            if self_correction_triggered:
                logger.warning("Rejecting LLM coordinator pick: %s", rejection_reason)
                fallback["self_correction_triggered"] = True
                fallback["rejection_reason"] = rejection_reason
            decision = {"outcome": "selected", **fallback}

        decision["candidate_count"] = len(candidates)
        log_decision(
            session,
            agent_type="coordinator_agent",
            event_type="coordinator.selection",
            request_id=state["alert_id"],
            decision=decision,
            confidence=decision.get("confidence"),
        )

    return {
        "coordinator_decision": decision,
        "log": [f"coordinator_agent: outcome={decision['outcome']} used_llm={decision.get('used_llm')}"],
    }
