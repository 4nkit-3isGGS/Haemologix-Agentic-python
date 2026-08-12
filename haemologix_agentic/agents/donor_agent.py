"""Donor agent: finds, scores, ranks and notifies eligible compatible donors.

Notifying a donor in this port means writing a DonorResponseHistory row with
status "notified" and an AlertResponse row with status PENDING. There is no
email/SMS integration in this project, that is out of scope, this comment
documents the deliberate stub.
"""
from __future__ import annotations

import datetime as dt
import logging

from sqlalchemy import select

from haemologix_agentic.agents.db_utils import log_decision, new_id, publish_event
from haemologix_agentic.agents.state import DonorCandidate, GraphState
from haemologix_agentic.db.models import AlertResponse, Donor, DonorProfile, DonorResponseHistory
from haemologix_agentic.db.session import get_session
from haemologix_agentic.domain.compatibility import compatible_donors
from haemologix_agentic.domain.eligibility import DonorEligibilityInput, check_eligibility
from haemologix_agentic.domain.geo import haversine_km
from haemologix_agentic.domain.scoring import donor_composite_score
from haemologix_agentic.llm.client import call_llm_json

logger = logging.getLogger(__name__)

# responseTime is stored in minutes for this port; the TS system does not expose the unit
# in the schema, minutes keeps the 0..300 range assumed by the responsiveness scoring formula.


def _donor_history(session, donor_id: str) -> tuple[int, int, float | None]:
    rows = session.execute(
        select(DonorResponseHistory).where(DonorResponseHistory.donorId == donor_id)
    ).scalars().all()
    total = len(rows)
    accepted = sum(1 for r in rows if r.status == "accepted")
    response_times = [r.responseTime for r in rows if r.responseTime is not None]
    avg_response = sum(response_times) / len(response_times) if response_times else None
    return total, accepted, avg_response


def _find_eligible_candidates(session, state: GraphState) -> list[DonorCandidate]:
    compatible_types = compatible_donors(state["blood_type"])
    stmt = select(Donor, DonorProfile).outerjoin(
        DonorProfile, DonorProfile.donorId == Donor.id
    ).where(
        Donor.status == "APPROVED",
        Donor.bloodGroup.in_(compatible_types),
        Donor.isAvailable.is_(True),
    )
    verified_ids = state.get("verified_donor_ids")
    if verified_ids is not None:
        stmt = stmt.where(Donor.id.in_(verified_ids))
    rows = session.execute(stmt).all()

    now = dt.datetime.utcnow()
    hour = now.hour
    candidates: list[DonorCandidate] = []
    for donor, profile in rows:
        # No profile yet, or medical screening not filled in: "not yet screened"
        # is not the same as "passed", so these donors can never be eligible.
        if profile is None or profile.hemoglobin is None or not all(
            [profile.hivTest, profile.hepatitisBTest, profile.hepatitisCTest, profile.syphilisTest, profile.malariaTest]
        ):
            continue
        if donor.latitude is None or donor.longitude is None:
            continue
        try:
            lat, lon = float(donor.latitude), float(donor.longitude)
        except ValueError:
            continue
        distance = haversine_km(state["hospital_lat"], state["hospital_lon"], lat, lon)
        if distance > state["search_radius_km"]:
            continue

        eligible, reasons = check_eligibility(
            DonorEligibilityInput(
                status=donor.status,
                date_of_birth=donor.dateOfBirth.date(),
                weight_kg=float(donor.weight),
                gender=donor.gender,
                last_donation=donor.lastDonationDate.date() if donor.lastDonationDate else None,
                never_donated=not donor.hasDonatedBefore,
                hemoglobin_g_dl=float(profile.hemoglobin),
                hiv_test=profile.hivTest,
                hepatitis_b_test=profile.hepatitisBTest,
                hepatitis_c_test=profile.hepatitisCTest,
                syphilis_test=profile.syphilisTest,
                malaria_test=profile.malariaTest,
                now=now.date(),
            )
        )
        if not eligible:
            continue

        total, accepted, avg_response = _donor_history(session, donor.id)
        days_since_last = (now.date() - donor.lastDonationDate.date()).days if donor.lastDonationDate else None

        score = donor_composite_score(
            distance_km=distance,
            max_radius_km=state["search_radius_km"],
            days_since_last_donation=days_since_last,
            total_alerts_received=total,
            accepted_count=accepted,
            avg_response_time_minutes=avg_response,
            hour_24=hour,
            urgency=state["urgency"],
            hemoglobin_g_dl=float(profile.hemoglobin),
            bmi=float(donor.bmi),
            recent_vaccinations=bool(profile.recentVaccinations),
            on_medications=bool(profile.medications and profile.medications.strip()),
        )
        candidates.append(
            DonorCandidate(
                donor_id=donor.id,
                blood_group=donor.bloodGroup,
                distance_km=round(distance, 2),
                score=score,
                latitude=lat,
                longitude=lon,
                email=donor.email,
            )
        )

    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def _algorithmic_strategy(urgency: str, eligible_count: int, units_needed: int) -> dict:
    if eligible_count == 0:
        trigger_inventory = True
    elif urgency == "critical" and eligible_count <= 5:
        trigger_inventory = True
    elif urgency == "high" and eligible_count <= 2:
        trigger_inventory = True
    elif urgency == "medium" and eligible_count == 0:
        trigger_inventory = True
    else:
        trigger_inventory = False
    notify_count = min(max(10, units_needed * 2), 50)
    return {
        "trigger_inventory": trigger_inventory,
        "notify_count": notify_count,
        "reasoning": f"algorithmic: urgency={urgency}, eligible_count={eligible_count}",
        "confidence": 1.0,
        "used_llm": False,
    }


def _llm_strategy(urgency: str, eligible_count: int, units_needed: int, top_scores: list[float]) -> dict | None:
    system = (
        "You are the donor matching strategy agent for a blood donation platform. "
        "Decide whether the inventory/blood bank network should also be searched in parallel "
        "with donor notification, and how many top-ranked donors to notify. "
        "Reply with a single JSON object only, no prose, with keys: "
        "trigger_inventory (boolean), notify_count (integer), confidence (0 to 1 float), reasoning (short string)."
    )
    user = (
        f"Urgency: {urgency}\n"
        f"Eligible compatible donors found: {eligible_count}\n"
        f"Units needed: {units_needed}\n"
        f"Top candidate scores: {top_scores[:10]}\n"
    )
    result = call_llm_json(system, user)
    if not result.used_llm or result.parsed is None:
        return None
    parsed = result.parsed
    if not isinstance(parsed.get("trigger_inventory"), bool) or not isinstance(parsed.get("notify_count"), int):
        logger.warning("LLM donor strategy output failed shape validation, rejecting: %r", parsed)
        return None
    if parsed["notify_count"] < 0 or parsed["notify_count"] > 200:
        logger.warning("LLM donor strategy notify_count out of sane bounds, rejecting: %r", parsed)
        return None
    parsed["used_llm"] = True
    return parsed


def donor_agent_node(state: GraphState) -> dict:
    with get_session() as session:
        candidates = _find_eligible_candidates(session, state)
        eligible_count = len(candidates)

        llm_strategy = _llm_strategy(
            state["urgency"], eligible_count, state["units_needed"], [c["score"] for c in candidates]
        )
        if eligible_count == 0:
            strategy = _algorithmic_strategy(state["urgency"], eligible_count, state["units_needed"])
            strategy["reasoning"] += " (forced: zero eligible donors always triggers inventory)"
        elif llm_strategy is not None:
            strategy = llm_strategy
        else:
            strategy = _algorithmic_strategy(state["urgency"], eligible_count, state["units_needed"])

        notify_count = min(strategy["notify_count"], eligible_count) if eligible_count else 0
        notified = candidates[:notify_count]

        for candidate in notified:
            session.add(
                DonorResponseHistory(
                    id=new_id(),
                    donorId=candidate["donor_id"],
                    requestId=state["alert_id"],
                    status="notified",
                    distance=candidate["distance_km"],
                    score=candidate["score"],
                )
            )
            session.add(
                AlertResponse(
                    id=new_id(),
                    alertId=state["alert_id"],
                    donorId=candidate["donor_id"],
                    status="PENDING",
                )
            )
            publish_event(
                session,
                "donor.candidate",
                {"alertId": state["alert_id"], "donorId": candidate["donor_id"], "score": candidate["score"]},
                "donor_agent",
            )

        log_decision(
            session,
            agent_type="donor_agent",
            event_type="donor.candidate",
            request_id=state["alert_id"],
            decision={
                "eligible_count": eligible_count,
                "notified_count": len(notified),
                "notified_donor_ids": [c["donor_id"] for c in notified],
                "strategy": strategy,
            },
            confidence=strategy.get("confidence", 1.0),
        )

    return {
        "eligible_donors": candidates,
        "ranked_donors": candidates,
        "notify_count": len(notified),
        "notified_donor_ids": [c["donor_id"] for c in notified],
        "donor_strategy": strategy,
        "log": [f"donor_agent: eligible={eligible_count} notified={len(notified)} trigger_inventory={strategy['trigger_inventory']}"],
    }
