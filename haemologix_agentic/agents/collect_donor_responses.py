"""Real donor response collector node.

Replaces simulate_donor_responses_node with a node that reads actual
DonorResponseHistory rows updated by real donor inbound webhooks/links.
"""
from __future__ import annotations

from sqlalchemy import select

from haemologix_agentic.agents.state import GraphState
from haemologix_agentic.db.models import DonorResponseHistory
from haemologix_agentic.db.session import get_session


def collect_donor_responses_node(state: GraphState) -> dict:
    """Reads actual accepted donor responses from DonorResponseHistory in DB."""
    notified_ids = state.get("notified_donor_ids", [])
    alert_id = state.get("alert_id")
    accepted_ids: list[str] = []

    if alert_id and notified_ids:
        with get_session() as session:
            rows = session.execute(
                select(DonorResponseHistory).where(
                    DonorResponseHistory.requestId == alert_id,
                    DonorResponseHistory.donorId.in_(notified_ids),
                    DonorResponseHistory.status == "accepted",
                )
            ).scalars().all()
            
            accepted_ids = list({row.donorId for row in rows})

    return {
        "accepted_donor_ids": accepted_ids,
        "log": [f"collect_donor_responses: accepted={len(accepted_ids)}/{len(notified_ids)}"],
    }
