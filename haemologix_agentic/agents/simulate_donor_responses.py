"""Synthetic donor response node, used only to make this offline demo runnable end to end.

This node does not exist in the real Haemologix system. In production, donors accept
or decline via an email/SMS link and the DonorResponseHistory/AlertResponse rows are
updated by an inbound webhook, not by a graph node. Here we randomly generate accept
or decline outcomes for the donors the donor agent notified, using a baseline
acceptance rate, so the coordinator agent has something real to select from without
waiting on a live human. This node should be deleted, not adapted, when this graph is
wired to real donor responses.
"""
from __future__ import annotations

import datetime as dt
import random

from sqlalchemy import select

from haemologix_agentic.agents.state import GraphState
from haemologix_agentic.db.models import AlertResponse, DonorResponseHistory
from haemologix_agentic.db.session import get_session

BASELINE_ACCEPTANCE_RATE = 0.30
CRITICAL_URGENCY_BONUS = 0.10


def simulate_donor_responses_node(state: GraphState) -> dict:
    acceptance_rate = BASELINE_ACCEPTANCE_RATE
    if state.get("urgency") == "critical":
        acceptance_rate += CRITICAL_URGENCY_BONUS

    accepted_ids: list[str] = []
    now = dt.datetime.utcnow()

    with get_session() as session:
        for donor_id in state.get("notified_donor_ids", []):
            history_row = session.execute(
                select(DonorResponseHistory)
                .where(
                    DonorResponseHistory.donorId == donor_id,
                    DonorResponseHistory.requestId == state["alert_id"],
                    DonorResponseHistory.status == "notified",
                )
                .order_by(DonorResponseHistory.createdAt.desc())
            ).scalars().first()
            if history_row is None:
                continue

            accepted = random.random() < acceptance_rate
            response_minutes = random.randint(2, 45)
            history_row.status = "accepted" if accepted else "declined"
            history_row.respondedAt = now
            history_row.responseTime = response_minutes
            if accepted:
                history_row.expectedArrival = now + dt.timedelta(minutes=response_minutes + 30)
                accepted_ids.append(donor_id)

            alert_response = session.execute(
                select(AlertResponse).where(
                    AlertResponse.donorId == donor_id, AlertResponse.alertId == state["alert_id"]
                )
            ).scalars().first()
            if alert_response is not None:
                alert_response.status = "CONFIRMED" if accepted else "DECLINED"
                alert_response.confirmed = accepted

    return {
        "accepted_donor_ids": accepted_ids,
        "simulated_responses": [
            {"donor_id": d, "status": "accepted" if d in accepted_ids else "declined"}
            for d in state.get("notified_donor_ids", [])
        ],
        "log": [f"simulate_donor_responses: accepted={len(accepted_ids)}/{len(state.get('notified_donor_ids', []))}"],
    }
