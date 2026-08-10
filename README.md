# Haemologix Agentic (Python / LangGraph)

This is a prototype port of Haemologix's blood-request fulfillment agent pipeline
from the production TypeScript codebase to Python, using LangGraph for real
orchestration instead of imperative fetch() calls and hand-written try/catch
fallback blocks. It exists to inform the design of a takehome assignment for
Agentic AI Developer candidates, and to show what the next version of this part
of the backend could look like on a real orchestration framework.

It reads and writes against the same staging Postgres database the TS system
uses (Neon, staging branch), so decisions this system writes land in the same
`AgentDecision` table the TS agents already write to, in the same shape.

## How this maps to the original TypeScript system

| TS concept | Python equivalent |
|---|---|
| `hospitalAgent.ts` (urgency detection) | `haemologix_agentic/agents/hospital_agent.py`, node `hospital_agent` |
| `donorAgent.ts` (matching + notification) | `haemologix_agentic/agents/donor_agent.py`, node `donor_agent` |
| donor scoring functions | `haemologix_agentic/domain/scoring.py` |
| `coordinatorAgent.ts` (final selection) | `haemologix_agentic/agents/coordinator_agent.py`, node `coordinator_agent` |
| `coordinatorAgent.ts`'s `handleNoResponseTimeout` manual re-check | a conditional graph edge, see Architecture below |
| `inventoryAgent.ts` (blood bank network search) | `haemologix_agentic/agents/inventory_agent.py`, node `inventory_agent` |
| ad hoc fetch()/try-catch wiring between routes | `haemologix_agentic/graph.py`, a compiled `StateGraph` |
| `AgentEvent` / `AgentDecision` tables | same tables, written by `haemologix_agentic/agents/db_utils.py` |

Not ported (explicitly out of scope per the spec this was built from): the
Logistics agent (transport ETA/route planning), the Verification agent (donor
registration eligibility screening), and outcome tracking/learning.

## Setup

Requires Python 3.11+ (developed and tested against 3.12).

```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# edit .env: set DATABASE_URL to a reachable Postgres instance with the
# Haemologix schema, and ANTHROPIC_API_KEY if you want to exercise real LLM
# calls (leave it blank to always exercise the deterministic fallback path)
```

## Running the seed script and tests

```
python scripts/seed_demo_data.py     # creates DEMO_ hospitals/donors and one alert
pytest                                 # runs the full suite, unit + integration
python scripts/cleanup_demo_data.py  # removes everything seed created
```

`pytest tests/test_llm_fallback.py` is the most important file in the suite: it
proves the LLM fallback path is correct under three failure modes (no API key,
a raised SDK exception, and an unparseable response), plus one test proving
the coordinator's self-correction logic rejects a hallucinated donor id rather
than trusting it. `tests/test_integration_graph.py` runs the compiled graph
end to end against the real staging database with no API key configured, so
every LLM-backed node is proven to fall back correctly under real orchestration,
not just in isolation.

## Running the API

```
uvicorn haemologix_agentic.api:app --reload
curl -X POST http://127.0.0.1:8000/orchestrate -H "Content-Type: application/json" \
  -d '{"alert_id": "<an existing Alert.id>"}'
```

## Graph architecture

```
START -> hospital_agent -> donor_agent
donor_agent -> simulate_donor_responses            (always)
donor_agent -> inventory_agent                     (only if donor_agent's strategy
                                                     decides donors alone are
                                                     insufficient, dual sourcing)
simulate_donor_responses -> coordinator_agent
coordinator_agent -> finalize                       (a donor was selected)
coordinator_agent -> inventory_agent                (no donor accepted, timeout fallback)
inventory_agent -> finalize
finalize -> END
```

Node responsibilities:

- **hospital_agent**: computes urgency (critical/high/medium/low) and a 0-100
  priority score for a shortage, from days of stock remaining and blood type
  rarity. Uses an LLM call to make the urgency call with full context, falls
  back to the deterministic thresholds on any failure. Publishes a
  `shortage.request` event.
- **donor_agent**: finds all approved, blood-type-compatible, medically
  eligible donors within the computed search radius, scores and ranks them
  with a five-factor weighted composite (distance, donation history,
  responsiveness, time of day, health), and decides via LLM (or algorithmic
  fallback) whether to also search the inventory network in parallel and how
  many donors to notify. Writes `DonorResponseHistory` (status "notified") and
  `AlertResponse` (status PENDING) rows. There is no email/SMS integration in
  this project, notifying a donor here means writing those rows, nothing else.
- **simulate_donor_responses**: this node does not exist in the real system.
  Real donors accept or decline via an email/SMS link, updating
  `DonorResponseHistory`/`AlertResponse` through an inbound webhook. Since this
  is an offline prototype with no live donors, this node randomly generates
  accept/decline outcomes for the donors the donor agent notified, using a
  baseline 30% acceptance rate (35% for critical urgency). It exists purely to
  make the graph runnable end to end without a human, and should be deleted,
  not adapted, when this is wired to real donor responses.
- **coordinator_agent**: scores every donor who accepted (eta, distance,
  historical reliability, health) and asks an LLM to pick one holistically,
  not just the highest algorithmic score. Validates the LLM's pick: the
  selected donor_id must actually be in the candidate list and confidence must
  clear `LLM_CONFIDENCE_THRESHOLD`, otherwise the pick is rejected and logged,
  and the highest-scoring candidate is used instead. If no donor accepted,
  routes to inventory_agent instead of hanging.
- **inventory_agent**: searches `InventoryUnit` rows across the hospital
  network (excluding the requesting hospital) for a compatible, unreserved,
  non-expiring unit, scores candidates (proximity, expiry FIFO, quantity,
  network feasibility), lets an LLM pick with the same self-correction
  guardrails as the coordinator, reserves the chosen unit, and creates a
  `TransportRequest`. Idempotent: if this node is reached twice in one run
  (both via donor_agent's dual-sourcing branch and coordinator_agent's
  timeout branch) it only reserves a unit once.
- **finalize**: reconciles whichever branch(es) ran into one `final_status`
  and upserts a `WorkflowState` row. Can run twice in a single graph
  invocation (see note below), the second run overwrites the first with the
  fully reconciled state.

## Why LangGraph over the imperative TS pattern

The TS system wires agents together with direct fetch() calls between Next.js
API routes, and every fallback (LLM failed, timeout, race condition) is a
hand-written try/catch or manual re-check living inside the calling function.
`coordinatorAgent.ts`'s `handleNoResponseTimeout` is a good example: it is a
second, separate code path that re-queries acceptance state by hand to patch
around a race condition, effectively re-implementing a small piece of control
flow that already exists conceptually as "what happens if nobody responds."

In this port, that same behavior is one conditional edge:
`coordinator_agent -> inventory_agent` when the outcome is
`no_acceptance_timeout`. Two things follow from that:

1. **Failure isolation.** Each node is a plain function with one job. If the
   inventory agent's LLM call hangs or throws, that failure is contained to
   the inventory_agent node and handled by its own fallback, it cannot corrupt
   state in the coordinator or donor agent, and the graph's structure makes it
   obvious which node produced which state. In the TS version, a fallback
   written inline inside a route handler can silently interact with whatever
   else that handler was doing.
2. **New branch cases are graph edges, not new control flow.** If a sixth
   scenario needs handling, for example "the selected donor no-shows, retry
   with the next-ranked candidate", it is a new conditional edge and possibly
   a new node, not a new nested try/catch inside an existing function. The
   full set of possible paths through the system is visible by reading
   `graph.py`, rather than being scattered across whichever route handlers
   happen to call each other.

The tradeoff is that LangGraph's parallel fan-out (donor_agent's dual-sourcing
branch) means a downstream join node like `finalize` can be invoked more than
once in a single run if two branches reach it through paths of different
length. This is handled here with an idempotent upsert rather than a plain
insert, that is a real constraint of the framework, not free lunch.

## Judgment calls and ambiguities

The spec was ground truth, but table structure, blank details and DB
enum constraints on the real staging database required some concrete
decisions. These are called out here rather than buried in code comments:

- **Daily blood usage rate.** The urgency calculation needs "days of stock
  remaining", which needs a daily usage rate. There is no historical
  consumption tracking table in the schema exposed to this project, so
  `hospital_agent.py` assumes a constant 2 units/day per blood type. This is a
  documented simplification, not a literal port of hidden TS logic (which
  presumably has real usage tracking this project doesn't have access to).
- **Priority score sub-formulas.** The spec specifies the three weight buckets
  (40 urgency / 30 rarity / 30 time criticality) but not the exact curve
  within each bucket. `urgency.py` uses a simple tiered/linear scheme that
  respects the stated point budgets and ordering (rarer type and less time
  remaining score higher).
- **`DonorResponseHistory.responseTime` unit.** The column is an untyped
  integer with no unit documented in the schema. This project assumes minutes,
  since the donor scoring formula's speed bonus (`max(0, min(30, 30 -
  avgResponseTimeMinutes/10))`) is only sensible over a 0-300 minute range.
- **`Alert.urgency` database enum has no LOW value.** The live `UrgencyLevel`
  Postgres enum only defines `MEDIUM`, `HIGH`, `CRITICAL`, there is no `LOW`.
  This project's own urgency assessment logic still supports all four levels
  internally (in graph state and in `AgentDecision.decision`, which is
  unconstrained JSONB), it simply never writes its own computed urgency back
  into the `Alert.urgency` column, since hospital_agent only reads that column
  as initial context, it does not own writes to it.
- **Coordinator timeout in an offline demo.** `COORDINATOR_TIMEOUT_SECONDS` is
  kept as a config value that would gate a real polling loop against live
  donor responses in production. Since `simulate_donor_responses` already
  generates every response before `coordinator_agent` runs, there is nothing
  to actually wait for in this offline prototype, so the timeout condition
  collapses to "zero donors accepted", which is the same terminal state a real
  timeout would produce.
- **LLM timeout mechanism.** Rather than reinventing a timeout wrapper, this
  project relies on the Anthropic SDK's own per-request `timeout` parameter
  (set from `LLM_TIMEOUT_SECONDS`), which is a real network-level timeout, not
  a cosmetic one. LangGraph's own retry primitives were considered for the
  LLM-backed nodes but not used, since a raised exception from the LLM client
  is already caught inside `call_llm_json` and turned into a clean fallback
  signal, wrapping that again in a LangGraph retry policy would only retry a
  call that is designed to fail closed, not retry usefully.
