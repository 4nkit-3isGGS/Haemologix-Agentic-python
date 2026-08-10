"""Deletes only the demo rows created by seed_demo_data.py.

Identifies demo rows by the same markers seed_demo_data.py writes: hospital names
prefixed DEMO_ and donor emails on the @demo.haemologix.test domain. Everything else
in the staging database is left untouched. Safe to run even if seed was run multiple
times, it sweeps every matching row, not just the most recent batch.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select

from haemologix_agentic.config import settings
from haemologix_agentic.db.models import (
    AgentDecision,
    AgentEvent,
    Alert,
    AlertResponse,
    Donor,
    DonorProfile,
    DonorResponseHistory,
    HospitalRegistration,
    InventoryUnit,
    TransportRequest,
    WorkflowState,
)
from haemologix_agentic.db.session import get_session


def cleanup() -> dict[str, int]:
    counts: dict[str, int] = {}
    with get_session() as session:
        demo_hospitals = session.execute(
            select(HospitalRegistration).where(
                HospitalRegistration.hospitalName.like(f"{settings.demo_name_prefix}%")
            )
        ).scalars().all()
        demo_hospital_ids = [h.id for h in demo_hospitals]

        demo_donors = session.execute(
            select(Donor).where(
                Donor.email.like(f"%@{settings.demo_email_domain}")
            )
        ).scalars().all()
        demo_donor_ids = [d.id for d in demo_donors]

        demo_alerts = session.execute(
            select(Alert).where(Alert.hospitalId.in_(demo_hospital_ids))
        ).scalars().all() if demo_hospital_ids else []
        demo_alert_ids = [a.id for a in demo_alerts]

        if demo_alert_ids:
            counts["AlertResponse"] = session.query(AlertResponse).filter(
                AlertResponse.alertId.in_(demo_alert_ids)
            ).delete(synchronize_session=False)
            counts["DonorResponseHistory"] = session.query(DonorResponseHistory).filter(
                DonorResponseHistory.requestId.in_(demo_alert_ids)
            ).delete(synchronize_session=False)
            counts["AgentDecision"] = session.query(AgentDecision).filter(
                AgentDecision.requestId.in_(demo_alert_ids)
            ).delete(synchronize_session=False)
            counts["WorkflowState"] = session.query(WorkflowState).filter(
                WorkflowState.requestId.in_(demo_alert_ids)
            ).delete(synchronize_session=False)

        if demo_donor_ids:
            counts["DonorResponseHistory_by_donor"] = session.query(DonorResponseHistory).filter(
                DonorResponseHistory.donorId.in_(demo_donor_ids)
            ).delete(synchronize_session=False)
            counts["AlertResponse_by_donor"] = session.query(AlertResponse).filter(
                AlertResponse.donorId.in_(demo_donor_ids)
            ).delete(synchronize_session=False)
            counts["DonorProfile"] = session.query(DonorProfile).filter(
                DonorProfile.donorId.in_(demo_donor_ids)
            ).delete(synchronize_session=False)

        if demo_hospital_ids:
            counts["TransportRequest"] = session.query(TransportRequest).filter(
                TransportRequest.fromHospitalId.in_(demo_hospital_ids)
                | TransportRequest.toHospitalId.in_(demo_hospital_ids)
            ).delete(synchronize_session=False)
            counts["InventoryUnit"] = session.query(InventoryUnit).filter(
                InventoryUnit.hospitalId.in_(demo_hospital_ids)
            ).delete(synchronize_session=False)

        counts["AgentEvent"] = session.query(AgentEvent).filter(
            AgentEvent.payload["alertId"].astext.in_(demo_alert_ids) if demo_alert_ids else False
        ).delete(synchronize_session=False) if demo_alert_ids else 0

        counts["Alert"] = session.query(Alert).filter(Alert.hospitalId.in_(demo_hospital_ids)).delete(
            synchronize_session=False
        ) if demo_hospital_ids else 0

        counts["Donor"] = session.query(Donor).filter(
            Donor.email.like(f"%@{settings.demo_email_domain}")
        ).delete(synchronize_session=False)

        counts["HospitalRegistration"] = session.query(HospitalRegistration).filter(
            HospitalRegistration.hospitalName.like(f"{settings.demo_name_prefix}%")
        ).delete(synchronize_session=False)

    return counts


if __name__ == "__main__":
    result = cleanup()
    print("Cleaned up demo data:")
    for key, value in result.items():
        print(f"  {key}: {value}")
