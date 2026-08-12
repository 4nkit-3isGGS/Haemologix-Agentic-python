"""FastAPI wrapper exposing orchestration and real inbound donor response endpoints."""
from __future__ import annotations

import datetime as dt
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, update

from haemologix_agentic.config import settings
from haemologix_agentic.db.models import Alert, AlertResponse, DonorResponseHistory, HospitalRegistration, WorkflowState
from haemologix_agentic.db.session import get_session
from haemologix_agentic.graph import compiled_graph
from haemologix_agentic.resolver import TERMINAL_STATUSES, resolve_alert
from haemologix_agentic.security import generate_response_token, verify_response_token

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


class GenerateTokenRequest(BaseModel):
    alert_id: str
    donor_id: str
    action: str = "accept"
    expires_in_seconds: int = 86400


class GenerateTokenResponse(BaseModel):
    token: str
    respond_url: str


class ApiRespondRequest(BaseModel):
    token: str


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


@app.post("/responses/generate-token", response_model=GenerateTokenResponse)
def generate_token(request: GenerateTokenRequest) -> GenerateTokenResponse:
    token = generate_response_token(
        alert_id=request.alert_id,
        donor_id=request.donor_id,
        action=request.action,
        expires_in_seconds=request.expires_in_seconds,
    )
    url = f"/responses/respond?token={token}"
    return GenerateTokenResponse(token=token, respond_url=url)


@app.get("/responses/respond")
def respond_get(token: str = Query(..., description="HMAC-signed donor response token")) -> dict[str, Any]:
    payload = verify_response_token(token)
    if payload is None:
        raise HTTPException(status_code=400, detail="Invalid or expired response link.")

    alert_id = payload["alert_id"]
    donor_id = payload["donor_id"]
    action = payload["action"].lower()

    if action not in ("accept", "decline"):
        raise HTTPException(status_code=400, detail="Invalid action in token.")

    donor_history_status = "accepted" if action == "accept" else "declined"
    alert_response_status = "CONFIRMED" if action == "accept" else "DECLINED"
    is_confirmed = action == "accept"

    now = dt.datetime.utcnow()

    with get_session() as session:
        # Check if alert/donor pair exists
        hist_row = session.execute(
            select(DonorResponseHistory).where(
                DonorResponseHistory.requestId == alert_id,
                DonorResponseHistory.donorId == donor_id,
            )
        ).scalars().first()

        if hist_row is None:
            raise HTTPException(status_code=404, detail="Alert or donor response record not found.")

        # Check if alert is already resolved in WorkflowState
        wf_state = session.execute(
            select(WorkflowState).where(WorkflowState.requestId == alert_id)
        ).scalars().first()

        if wf_state and wf_state.status in TERMINAL_STATUSES:
            # If THIS donor already responded earlier, double response -> 409
            if hist_row.status in ("accepted", "declined"):
                raise HTTPException(status_code=409, detail="You have already responded to this notification.")

            # Late response from a different notified donor: update history for metrics
            session.execute(
                update(DonorResponseHistory)
                .where(
                    DonorResponseHistory.donorId == donor_id,
                    DonorResponseHistory.requestId == alert_id,
                    DonorResponseHistory.status == "notified",
                )
                .values(
                    status=donor_history_status,
                    respondedAt=now,
                    confirmed=is_confirmed,
                )
            )
            session.commit()
            return {
                "status": "recorded_late",
                "message": "Thank you, but this blood request has already been resolved.",
                "alert_id": alert_id,
                "donor_id": donor_id,
            }

        # Atomic conditional UPDATE — checked by rowcount (closes TOCTOU race window)
        res1 = session.execute(
            update(DonorResponseHistory)
            .where(
                DonorResponseHistory.donorId == donor_id,
                DonorResponseHistory.requestId == alert_id,
                DonorResponseHistory.status == "notified",
            )
            .values(
                status=donor_history_status,
                respondedAt=now,
                confirmed=is_confirmed,
            )
        )

        res2 = session.execute(
            update(AlertResponse)
            .where(
                AlertResponse.donorId == donor_id,
                AlertResponse.alertId == alert_id,
                AlertResponse.status == "PENDING",
            )
            .values(
                status=alert_response_status,
                confirmed=is_confirmed,
            )
        )

        session.commit()

        if res1.rowcount == 0 and res2.rowcount == 0:
            raise HTTPException(status_code=409, detail="You have already responded to this notification.")

    # Trigger resolution check
    resolution = resolve_alert(alert_id)

    return {
        "status": "success",
        "action": action,
        "message": f"Response '{action}' recorded successfully.",
        "alert_id": alert_id,
        "donor_id": donor_id,
        "resolution": resolution,
    }


@app.post("/responses/api/respond")
def respond_post(request: ApiRespondRequest) -> dict[str, Any]:
    return respond_get(token=request.token)
