"""End to end test against the real staging database using seeded demo data.

Requires DATABASE_URL to point at a reachable Postgres instance and no
ANTHROPIC_API_KEY (or an invalid one) so every LLM-backed node exercises its
fallback path, this also doubles as proof the fallback path produces a valid,
self-consistent decision under real orchestration, not just in isolation.
"""
from __future__ import annotations

import os

import pytest
from sqlalchemy import select

from haemologix_agentic.config import settings
from haemologix_agentic.db.models import AgentDecision
from haemologix_agentic.db.session import get_session
from haemologix_agentic.graph import compiled_graph

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL not configured")


@pytest.fixture()
def seeded():
    from scripts.cleanup_demo_data import cleanup
    from scripts.seed_demo_data import seed

    ids = seed()
    yield ids
    cleanup()


def test_full_graph_run_produces_fulfillment_and_decisions(seeded, monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)

    initial_state = {
        "alert_id": seeded["alert_id"],
        "hospital_id": seeded["requesting_hospital_id"],
        "blood_type": "O+",
        "units_needed": 3,
        "hospital_lat": 12.9716,
        "hospital_lon": 77.5946,
        "log": [],
    }

    result = compiled_graph.invoke(initial_state)

    assert result["final_status"] in ("fulfilled_by_donor", "fulfilled_by_inventory", "unfulfilled")
    assert result["urgency"] in ("critical", "high", "medium", "low")
    assert result["final_status"] != "unfulfilled", "seeded demo data should always produce a donor or inventory match"

    with get_session() as session:
        decisions = session.execute(
            select(AgentDecision).where(AgentDecision.requestId == seeded["alert_id"])
        ).scalars().all()

    agent_types = {d.agentType for d in decisions}
    assert "hospital_agent" in agent_types
    assert "donor_agent" in agent_types
    assert len(decisions) >= 2

    for decision in decisions:
        assert isinstance(decision.decision, dict)
        payload_used_llm = decision.decision.get("used_llm", decision.decision.get("strategy", {}).get("used_llm"))
        if payload_used_llm is not None:
            assert payload_used_llm is False, "no ANTHROPIC_API_KEY is set, every decision must be algorithmic"


def test_coordinator_or_inventory_decision_is_self_consistent(seeded, monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)

    initial_state = {
        "alert_id": seeded["alert_id"],
        "hospital_id": seeded["requesting_hospital_id"],
        "blood_type": "O+",
        "units_needed": 3,
        "hospital_lat": 12.9716,
        "hospital_lon": 77.5946,
        "log": [],
    }

    result = compiled_graph.invoke(initial_state)

    coordinator_decision = result.get("coordinator_decision") or {}
    inventory_decision = result.get("inventory_decision") or {}

    if coordinator_decision.get("outcome") == "selected":
        assert coordinator_decision["selected_donor_id"] in [
            c["donor_id"] for c in result.get("eligible_donors", [])
        ]
    if inventory_decision.get("outcome") == "reserved":
        assert inventory_decision["confidence"] >= 0
        assert inventory_decision["transport_request_id"]
