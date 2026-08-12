"""Tests for the inbound donor response endpoints (/responses/respond).

Covers edge cases:
- Double response (409 Conflict)
- Late response on an already resolved alert (200 informational)
- Invalid or expired HMAC token (400 Bad Request)
- Unknown alert/donor pair (404 Not Found)
- Valid Accept and Decline state updates
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from haemologix_agentic.api import app
from haemologix_agentic.db.models import AlertResponse, DonorResponseHistory, WorkflowState
from haemologix_agentic.db.session import get_session
from haemologix_agentic.security import generate_response_token

client = TestClient(app)


@pytest.fixture()
def seeded():
    from scripts.cleanup_demo_data import cleanup
    from scripts.seed_demo_data import seed
    from haemologix_agentic.agents.donor_agent import donor_agent_node
    from haemologix_agentic.agents.hospital_agent import hospital_agent_node

    ids = seed()

    # Notify donors so DonorResponseHistory and AlertResponse rows exist
    initial_state = {
        "alert_id": ids["alert_id"],
        "hospital_id": ids["requesting_hospital_id"],
        "blood_type": "O+",
        "units_needed": 3,
        "hospital_lat": 12.9716,
        "hospital_lon": 77.5946,
        "log": [],
    }
    s1 = hospital_agent_node(initial_state)
    initial_state.update(s1)
    s2 = donor_agent_node(initial_state)
    initial_state.update(s2)

    ids["notified_donor_ids"] = initial_state.get("notified_donor_ids", ids["donor_ids"])

    yield ids
    cleanup()


def test_valid_donor_accept_response(seeded):
    alert_id = seeded["alert_id"]
    donor_id = seeded["notified_donor_ids"][0]

    token = generate_response_token(alert_id, donor_id, action="accept")
    response = client.get(f"/responses/respond?token={token}")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert data["action"] == "accept"

    with get_session() as session:
        hist = session.execute(
            select(DonorResponseHistory).where(
                DonorResponseHistory.requestId == alert_id,
                DonorResponseHistory.donorId == donor_id,
            )
        ).scalars().first()
        assert hist is not None
        assert hist.status == "accepted"
        assert hist.confirmed is True

        alert_resp = session.execute(
            select(AlertResponse).where(
                AlertResponse.alertId == alert_id,
                AlertResponse.donorId == donor_id,
            )
        ).scalars().first()
        assert alert_resp is not None
        assert alert_resp.status == "CONFIRMED"
        assert alert_resp.confirmed is True


def test_valid_donor_decline_response(seeded):
    alert_id = seeded["alert_id"]
    donor_id = seeded["notified_donor_ids"][0]

    token = generate_response_token(alert_id, donor_id, action="decline")
    response = client.get(f"/responses/respond?token={token}")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert data["action"] == "decline"

    with get_session() as session:
        hist = session.execute(
            select(DonorResponseHistory).where(
                DonorResponseHistory.requestId == alert_id,
                DonorResponseHistory.donorId == donor_id,
            )
        ).scalars().first()
        assert hist is not None
        assert hist.status == "declined"
        assert hist.confirmed is False

        alert_resp = session.execute(
            select(AlertResponse).where(
                AlertResponse.alertId == alert_id,
                AlertResponse.donorId == donor_id,
            )
        ).scalars().first()
        assert alert_resp is not None
        assert alert_resp.status == "DECLINED"
        assert alert_resp.confirmed is False


def test_double_response_returns_409(seeded):
    alert_id = seeded["alert_id"]
    donor_id = seeded["notified_donor_ids"][0]

    token1 = generate_response_token(alert_id, donor_id, action="accept")
    res1 = client.get(f"/responses/respond?token={token1}")
    assert res1.status_code == 200

    token2 = generate_response_token(alert_id, donor_id, action="decline")
    res2 = client.get(f"/responses/respond?token={token2}")
    assert res2.status_code == 409
    assert "already responded" in res2.json()["detail"]


def test_late_response_after_resolved_returns_200_informational(seeded):
    alert_id = seeded["alert_id"]
    donor_id = seeded["notified_donor_ids"][0]

    # Seed a terminal WorkflowState
    with get_session() as session:
        wf = WorkflowState(
            id="test-wf-id",
            requestId=alert_id,
            status="fulfilled_by_inventory",
            currentStep="finalize",
            metadata_={},
            fulfillmentPlan={},
        )
        session.add(wf)
        session.commit()

    token = generate_response_token(alert_id, donor_id, action="accept")
    response = client.get(f"/responses/respond?token={token}")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "recorded_late"
    assert "already been resolved" in data["message"]


def test_invalid_token_returns_400():
    response = client.get("/responses/respond?token=invalid.tampered.token")
    assert response.status_code == 400
    assert "Invalid or expired" in response.json()["detail"]


def test_unknown_alert_donor_pair_returns_404():
    token = generate_response_token("nonexistent-alert", "nonexistent-donor", action="accept")
    response = client.get(f"/responses/respond?token={token}")
    assert response.status_code == 404
    assert "not found" in response.json()["detail"]
