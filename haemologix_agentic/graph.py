"""Builds the LangGraph StateGraph wiring the five agent nodes together.

Node map:
  hospital_agent            shortage detection and urgency assessment for one Alert.
  donor_agent                finds, scores and notifies eligible compatible donors.
  simulate_donor_responses   offline-only stand-in for real donor accept/decline webhooks.
  coordinator_agent          picks one donor from those who accepted, or signals timeout.
  inventory_agent            searches the hospital network for a compatible blood unit.
  finalize                   reconciles whichever branch(es) ran into one outcome.

Edges:
  START -> hospital_agent -> donor_agent
  donor_agent -> simulate_donor_responses (always)
  donor_agent -> inventory_agent (only if the donor agent's strategy says donors alone
                are insufficient, this is the "dual sourcing" parallel branch)
  simulate_donor_responses -> coordinator_agent
  coordinator_agent -> finalize (a donor was selected)
  coordinator_agent -> inventory_agent (no donor accepted, timeout fallback)
  inventory_agent -> finalize
  finalize -> END

Note on the two ways to reach inventory_agent: this expresses, as declarative graph
edges, exactly what the original TS coordinatorAgent.ts's handleNoResponseTimeout
did by hand with an imperative re-check. The inventory_agent node itself is
idempotent (guarded by inventory_already_ran) so it is safe regardless of which
edge, or both, trigger it in a given run.
"""
from __future__ import annotations

from typing import Literal

from langgraph.graph import END, START, StateGraph

from haemologix_agentic.agents.collect_donor_responses import collect_donor_responses_node
from haemologix_agentic.agents.coordinator_agent import coordinator_agent_node
from haemologix_agentic.agents.donor_agent import donor_agent_node
from haemologix_agentic.agents.finalize import finalize_node
from haemologix_agentic.agents.hospital_agent import hospital_agent_node
from haemologix_agentic.agents.inventory_agent import inventory_agent_node
from haemologix_agentic.agents.verification_agent import verification_agent_node
from haemologix_agentic.agents.state import GraphState


def _route_after_donor(state: GraphState) -> list[str]:
    nodes = ["simulate_donor_responses"]
    if state.get("donor_strategy", {}).get("trigger_inventory"):
        nodes.append("inventory_agent")
    return nodes


def _route_after_coordinator(state: GraphState) -> Literal["inventory_agent", "finalize"]:
    outcome = state.get("coordinator_decision", {}).get("outcome")
    return "inventory_agent" if outcome == "no_acceptance_timeout" else "finalize"


def build_graph():
    graph = StateGraph(GraphState)

    graph.add_node("hospital_agent", hospital_agent_node)
    graph.add_node("verification_agent", verification_agent_node)
    graph.add_node("donor_agent", donor_agent_node)
    graph.add_node("simulate_donor_responses", collect_donor_responses_node)
    graph.add_node("coordinator_agent", coordinator_agent_node)
    graph.add_node("inventory_agent", inventory_agent_node)
    graph.add_node("finalize", finalize_node)

    graph.add_edge(START, "hospital_agent")
    graph.add_edge("hospital_agent", "verification_agent")
    graph.add_edge("verification_agent", "donor_agent")
    graph.add_conditional_edges("donor_agent", _route_after_donor)
    graph.add_edge("simulate_donor_responses", "coordinator_agent")
    graph.add_conditional_edges("coordinator_agent", _route_after_coordinator)
    graph.add_edge("inventory_agent", "finalize")
    graph.add_edge("finalize", END)

    return graph.compile()


compiled_graph = build_graph()
