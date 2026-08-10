"""Terminal node: reconciles whichever branch(es) ran and writes a WorkflowState summary row.

finalize can be reached twice in one run (once via inventory_agent's dual-sourcing
branch, once via coordinator_agent's own branch) if the donor agent fanned out into
both simulate_donor_responses and inventory_agent in parallel. WorkflowState.requestId
has a unique constraint, so this upserts rather than inserts, the second run overwrites
the first with a fully reconciled view since all state channels are merged by then.
"""
from __future__ import annotations

from sqlalchemy.dialects.postgresql import insert as pg_insert

from haemologix_agentic.agents.db_utils import new_id
from haemologix_agentic.agents.state import GraphState
from haemologix_agentic.db.models import WorkflowState
from haemologix_agentic.db.session import get_session


def finalize_node(state: GraphState) -> dict:
    coordinator_decision = state.get("coordinator_decision") or {}
    inventory_decision = state.get("inventory_decision") or {}

    if coordinator_decision.get("outcome") == "selected":
        final_status = "fulfilled_by_donor"
    elif inventory_decision.get("outcome") == "reserved":
        final_status = "fulfilled_by_inventory"
    else:
        final_status = "unfulfilled"

    row = {
        "id": new_id(),
        "requestId": state["alert_id"],
        "status": final_status,
        "currentStep": "finalize",
        "metadata_": {
            "urgency": state.get("urgency"),
            "notified_count": state.get("notify_count"),
            "accepted_count": len(state.get("accepted_donor_ids", [])),
        },
        "fulfillmentPlan": {
            "coordinator_decision": coordinator_decision,
            "inventory_decision": inventory_decision,
        },
    }

    with get_session() as session:
        stmt = pg_insert(WorkflowState).values(**row)
        stmt = stmt.on_conflict_do_update(
            index_elements=[WorkflowState.requestId],
            set_={
                "status": stmt.excluded["status"],
                "currentStep": stmt.excluded["currentStep"],
                "metadata": stmt.excluded["metadata"],
                "fulfillmentPlan": stmt.excluded["fulfillmentPlan"],
                "updatedAt": stmt.excluded["updatedAt"],
            },
        )
        session.execute(stmt)

    return {
        "final_status": final_status,
        "log": [f"finalize: final_status={final_status}"],
    }
