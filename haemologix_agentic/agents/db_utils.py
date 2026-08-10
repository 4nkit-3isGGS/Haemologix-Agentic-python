"""Shared helpers every agent node uses to write events and decisions to Postgres."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from haemologix_agentic.db.models import AgentDecision, AgentEvent


def new_id() -> str:
    return uuid.uuid4().hex


def publish_event(session: Session, event_type: str, payload: dict[str, Any], agent_type: str) -> str:
    """Writes a row to AgentEvent, the same event bus table the TS system uses."""
    event = AgentEvent(id=new_id(), type=event_type, payload=payload, processed=False, agentType=agent_type)
    session.add(event)
    session.flush()
    return event.id


def log_decision(
    session: Session,
    agent_type: str,
    event_type: str,
    decision: dict[str, Any],
    request_id: str | None = None,
    event_id: str | None = None,
    confidence: float | None = None,
) -> str:
    """Writes a row to AgentDecision in the same shape the TS agents already produce."""
    row = AgentDecision(
        id=new_id(),
        agentType=agent_type,
        eventType=event_type,
        eventId=event_id,
        requestId=request_id,
        decision=decision,
        confidence=confidence,
    )
    session.add(row)
    session.flush()
    return row.id
