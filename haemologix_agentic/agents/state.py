"""Graph state shared across all nodes.

Uses a TypedDict, the standard LangGraph state shape, so each node returns a
partial dict of only the keys it writes and LangGraph merges it into state.
"""
from __future__ import annotations

import operator
from typing import Annotated, Any, Optional, TypedDict


class DonorCandidate(TypedDict):
    donor_id: str
    blood_group: str
    distance_km: float
    score: float
    latitude: float
    longitude: float
    email: str


class GraphState(TypedDict, total=False):
    alert_id: str
    hospital_id: str
    blood_type: str
    units_needed: int
    hospital_lat: float
    hospital_lon: float

    # hospital_agent output
    urgency: str
    priority_score: float
    search_radius_km: float
    hospital_event_id: str

    # verification_agent output
    verified_donor_ids: list[str]

    # donor_agent output
    eligible_donors: list[DonorCandidate]
    ranked_donors: list[DonorCandidate]
    notify_count: int
    notified_donor_ids: list[str]
    donor_strategy: dict[str, Any]

    # simulate_donor_responses output (offline demo only, see README)
    simulated_responses: list[dict[str, Any]]
    accepted_donor_ids: list[str]

    # coordinator_agent output
    coordinator_decision: dict[str, Any]

    # inventory_agent output
    inventory_decision: Optional[dict[str, Any]]
    inventory_already_ran: bool

    # final outcome
    final_status: str
    # Annotated with operator.add because donor_agent can fan out to two nodes
    # (simulate_donor_responses and inventory_agent) that run in the same superstep,
    # both appending to this list, LangGraph requires a reducer for concurrent writes.
    log: Annotated[list[str], operator.add]
