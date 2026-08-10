"""FastAPI wrapper exposing a single orchestration endpoint for the agent graph."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from haemologix_agentic.db.models import Alert, HospitalRegistration
from haemologix_agentic.db.session import get_session
from haemologix_agentic.graph import compiled_graph

app = FastAPI(title="Haemologix Agentic (Python/LangGraph)")


class OrchestrateRequest(BaseModel):
    alert_id: str


class OrchestrateResponse(BaseModel):
    alert_id: str
    final_status: str
    urgency: str
    coordinator_decision: dict | None = None
    inventory_decision: dict | None = None
    log: list[str]


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/orchestrate", response_model=OrchestrateResponse)
def orchestrate(request: OrchestrateRequest) -> OrchestrateResponse:
    with get_session() as session:
        alert = session.execute(select(Alert).where(Alert.id == request.alert_id)).scalars().first()
        if alert is None:
            raise HTTPException(status_code=404, detail="alert not found")
        hospital = session.get(HospitalRegistration, alert.hospitalId)
        if hospital is None or hospital.latitude is None or hospital.longitude is None:
            raise HTTPException(status_code=422, detail="hospital location missing")

        initial_state = {
            "alert_id": alert.id,
            "hospital_id": alert.hospitalId,
            "blood_type": alert.bloodType,
            "units_needed": int(alert.unitsNeeded),
            "hospital_lat": float(hospital.latitude),
            "hospital_lon": float(hospital.longitude),
            "log": [],
        }

    result = compiled_graph.invoke(initial_state)

    return OrchestrateResponse(
        alert_id=request.alert_id,
        final_status=result.get("final_status", "unfulfilled"),
        urgency=result.get("urgency", "unknown"),
        coordinator_decision=result.get("coordinator_decision"),
        inventory_decision=result.get("inventory_decision"),
        log=result.get("log", []),
    )
