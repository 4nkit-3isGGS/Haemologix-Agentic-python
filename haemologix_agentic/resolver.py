"""Alert resolution trigger and workflow execution manager."""
from __future__ import annotations

from sqlalchemy import select

from haemologix_agentic.agents.coordinator_agent import coordinator_agent_node
from haemologix_agentic.agents.finalize import finalize_node
from haemologix_agentic.agents.inventory_agent import inventory_agent_node
from haemologix_agentic.db.models import Alert, DonorResponseHistory, HospitalRegistration, WorkflowState
from haemologix_agentic.db.session import get_session

TERMINAL_STATUSES = {"fulfilled_by_donor", "fulfilled_by_inventory", "unfulfilled"}


def resolve_alert(alert_id: str) -> dict:
    """Executes graph resolution for an alert if it has not already been finalized.
    
    Guarded by WorkflowState check so it only ever runs once per alert.
    Executes coordinator_agent_node -> (inventory_agent_node) -> finalize_node directly
    without re-notifying donors.
    """
    with get_session() as session:
        wf_state = session.execute(
            select(WorkflowState).where(WorkflowState.requestId == alert_id)
        ).scalars().first()
        
        if wf_state and wf_state.status in TERMINAL_STATUSES:
            return {
                "resolved": False,
                "reason": "already_resolved",
                "final_status": wf_state.status,
                "log": [f"resolve_alert: skipped, alert {alert_id} already resolved with status {wf_state.status}"],
            }
            
        alert = session.execute(select(Alert).where(Alert.id == alert_id)).scalars().first()
        if alert is None:
            return {
                "resolved": False,
                "reason": "not_found",
                "log": [f"resolve_alert: alert {alert_id} not found"],
            }
            
        hospital = session.get(HospitalRegistration, alert.hospitalId)
        lat = float(hospital.latitude) if hospital and hospital.latitude is not None else 0.0
        lon = float(hospital.longitude) if hospital and hospital.longitude is not None else 0.0

        hist_rows = session.execute(
            select(DonorResponseHistory).where(DonorResponseHistory.requestId == alert_id)
        ).scalars().all()

        notified_donor_ids = list({h.donorId for h in hist_rows})
        accepted_donor_ids = list({h.donorId for h in hist_rows if h.status == "accepted"})

        state = {
            "alert_id": alert.id,
            "hospital_id": alert.hospitalId,
            "blood_type": alert.bloodType,
            "units_needed": int(alert.unitsNeeded),
            "hospital_lat": lat,
            "hospital_lon": lon,
            "urgency": alert.urgency.lower() if alert.urgency else "high",
            "notified_donor_ids": notified_donor_ids,
            "accepted_donor_ids": accepted_donor_ids,
            "notify_count": len(notified_donor_ids),
            "log": ["resolve_alert: executing resolution nodes"],
        }

    # Execute resolution nodes directly (Section 2.2 of Architecture Plan v2)
    coord_res = coordinator_agent_node(state)
    state.update(coord_res)

    if state.get("coordinator_decision", {}).get("outcome") == "no_acceptance_timeout":
        inv_res = inventory_agent_node(state)
        state.update(inv_res)

    final_res = finalize_node(state)
    state.update(final_res)

    return {
        "resolved": True,
        "final_status": state.get("final_status", "unfulfilled"),
        "urgency": state.get("urgency", "unknown"),
        "coordinator_decision": state.get("coordinator_decision"),
        "inventory_decision": state.get("inventory_decision"),
        "log": state.get("log", []),
    }
