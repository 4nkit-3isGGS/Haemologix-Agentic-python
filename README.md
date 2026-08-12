# Haemologix Agentic (Python / LangGraph)

This is an agentic blood-request fulfillment pipeline ported from the production TypeScript codebase to Python, using LangGraph for real orchestration instead of imperative `fetch()` calls and hand-written try/catch fallback blocks.

It reads and writes against the same staging Postgres database the TS system uses (Neon, staging branch), so decisions written by this system land in the same `AgentDecision` table in the exact expected schema shape.

---

## How this maps to the original TypeScript system

| TS concept | Python equivalent | Node / Module |
|---|---|---|
| `hospitalAgent.ts` (urgency detection) | `haemologix_agentic/agents/hospital_agent.py` | `hospital_agent` |
| `verificationAgent.ts` (donor screening) | `haemologix_agentic/agents/verification_agent.py` | `verification_agent` |
| `donorAgent.ts` (matching + notification) | `haemologix_agentic/agents/donor_agent.py` | `donor_agent` |
| donor scoring functions | `haemologix_agentic/domain/scoring.py` | domain utilities |
| `coordinatorAgent.ts` (final selection) | `haemologix_agentic/agents/coordinator_agent.py` | `coordinator_agent` |
| `inventoryAgent.ts` (blood bank search) | `haemologix_agentic/agents/inventory_agent.py` | `inventory_agent` |
| Inbound Donor Response Links | `haemologix_agentic/security.py`, `api.py` | `/responses/respond` |
| Alert Resolution Trigger | `haemologix_agentic/resolver.py` | `resolve_alert` |
| Compiled Graph Workflow | `haemologix_agentic/graph.py` | compiled `StateGraph` |
| `AgentEvent` / `AgentDecision` tables | database ORM models | `haemologix_agentic/agents/db_utils.py` |

---

## Graph Architecture & Workflow Flow

```text
START -> hospital_agent -> verification_agent -> donor_agent
donor_agent -> collect_donor_responses            (always)
donor_agent -> inventory_agent                     (only if donor_agent's strategy
                                                     decides donors alone are
                                                     insufficient, dual sourcing)
collect_donor_responses -> coordinator_agent
coordinator_agent -> finalize                       (a donor was selected)
coordinator_agent -> inventory_agent                (no donor accepted, timeout fallback)
inventory_agent -> finalize
finalize -> END
```

### Node Responsibilities

- **`hospital_agent`**: Computes urgency (critical/high/medium/low) and a 0–100 priority score for a shortage based on days of stock remaining and blood type rarity. Uses an LLM call to make the urgency call with full context, falling back to deterministic thresholds on any failure. Publishes a `shortage.request` event.
- **`verification_agent`**: Autonomous donor screening node. Screens candidate donors against medical criteria (age 18–65, weight >= 50kg, BMI >= 18.5, hemoglobin >= 12.5 g/dL, and negative disease tests for HIV, Hep B, Hep C, Syphilis, and Malaria). Uses LLM reasoning alongside hard medical safety overrides to filter out unverified or ineligible donors before candidate selection.
- **`donor_agent`**: Finds approved, blood-type-compatible, medically verified donors within the search radius. Scores and ranks candidates using a five-factor composite (distance, donation history, responsiveness, time of day, health), and decides via LLM (or algorithmic fallback) whether to trigger dual-sourcing with inventory and how many donors to notify. Writes `DonorResponseHistory` (status `notified`) and `AlertResponse` (status `PENDING`) rows.
- **`collect_donor_responses`**: Reads real donor response states (`accepted` / `declined`) recorded in `DonorResponseHistory` via inbound donor HTTP webhooks. Replaces offline random simulation while preserving downstream node interfaces.
- **`coordinator_agent`**: Scores every donor who accepted (ETA, distance, historical reliability, health) and asks an LLM to select a donor. Enforces self-correction guardrails: validates that the LLM's selected `donor_id` exists in the candidate pool and that confidence clears `LLM_CONFIDENCE_THRESHOLD`. If no donor accepted, routes to `inventory_agent`.
- **`inventory_agent`**: Searches `InventoryUnit` rows across the hospital network for a compatible, unreserved, non-expiring unit. Scores candidates, uses LLM selection with self-correction guardrails, reserves the chosen unit, and creates a `TransportRequest`. Idempotent execution prevents duplicate reservations.
- **`finalize`**: Reconciles execution outcomes into a `final_status` (`fulfilled_by_donor`, `fulfilled_by_inventory`, `unfulfilled`) and upserts a `WorkflowState` record.

---

## Real Inbound Donor Response & Security API

Real donor responses are handled via cryptographically signed HMAC-SHA256 URLs:

1. **Token Generation (`POST /responses/generate-token`)**: Creates signed, time-bounded tokens containing `alert_id`, `donor_id`, `action` (`accept`/`decline`), and expiration `exp`.
2. **Inbound Webhook (`GET /responses/respond?token=...`)**:
   - Validates signature and expiration via `haemologix_agentic.security`.
   - Executes single-transaction atomic conditional SQL `UPDATE` statements to prevent double-tap race conditions (returns `409 Conflict` if already answered).
   - Enforces exact database schema contracts: `AlertResponse.status` (`CONFIRMED`/`DECLINED`) and `DonorResponseHistory.status` (`accepted`/`declined`).
   - Invokes `resolve_alert(alert_id)`.
3. **Idempotent Alert Resolution (`haemologix_agentic.resolver.resolve_alert`)**:
   - Guarded by `WorkflowState.status` terminal status check (`fulfilled_by_donor`, `fulfilled_by_inventory`, `unfulfilled`).
   - Executes `coordinator_agent` -> (`inventory_agent`) -> `finalize` asynchronously when all notified donors answer or timeout elapses.

---

## Setup & Execution

### Installation

Requires Python 3.11+ (developed and tested against Python 3.12).

```bash
python -m venv .venv
# Windows:
.\.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

### Running Tests

```bash
# Run full 82-test suite (unit + integration)
pytest
```

### Test Coverage Highlights
- `tests/test_verification_agent.py`: Medical screening rules & `verification_agent` node.
- `tests/test_donor_response_endpoint.py`: Inbound response API, 409 double response, 200 late response informational handling, 400 invalid HMAC token, 404 unknown pair.
- `tests/test_resolve_alert.py`: Resolution trigger idempotency & terminal state handling.
- `tests/test_integration_graph.py`: Full end-to-end LangGraph execution against staging database.
- `tests/test_llm_fallback.py`: Zero-API-key algorithmic fallback & self-correction paths.

### Running the API

```bash
uvicorn haemologix_agentic.api:app --reload
```

---

## Key Design Principles & Reasoning

- **Non-Invasive Graph Wiring**: Preserved `compiled_graph` structure to prevent breaking changes while seamlessly adding verification screening and real response integration.
- **TOCTOU Protection**: Single-query atomic `UPDATE ... WHERE status = 'notified'` eliminates Time-of-Check to Time-of-Use double-response race conditions.
- **Medical Safety Override**: Hard-coded safety overrides forcibly reject donors failing critical medical gates (Age, Weight, Hemoglobin, Disease Tests), overriding LLM hallucinations.
- **Idempotency**: Resolution workflows and inventory reservations verify terminal `WorkflowState` status before executing state modifications.

