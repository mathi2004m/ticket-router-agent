# Switchyard: human-supervised support ticket routing

An agent that reads a support ticket, chooses an action, pauses for a person
before money moves, and records every step.

Built with LangChain, LangGraph, the Groq API, FastAPI, Celery, Redis and Postgres.

> **Maturity:** a working reference implementation with a production-style
> architecture. Refunds and bug filing are simulated. See
> [Production readiness](#production-readiness) before using real customer data.

## Problem statement

Support teams receive a mixed stream of questions, bug reports and refund
requests in free text. Someone has to read each one, decide where it goes, act
and reply. Manual triage delays simple questions, and full automation is risky:
a language model can misread a ticket and trigger an action that is hard to undo.

**The challenge:** automate routine triage while keeping a person in control of
high-risk actions, and keep enough of a record to explain what happened.

## What this project solves

| Problem | Approach |
|---|---|
| Manual sorting of free-text tickets | The model selects one of four typed tools |
| Unsafe automation | Refunds pause until staff approve or reject |
| Malformed model output | Each tool validates its input against a schema |
| Repeated actions | One approval decision per ticket; only document search is retried |
| Slow model calls blocking requests | Work runs in a background worker |
| Hard-to-debug agent behaviour | Each completed step is logged and can be replayed |

## Who can use it

| User | How it helps |
|---|---|
| Support agents | Review refunds and see drafted replies |
| Support leads | See which action was chosen for each recent ticket, and why it failed |
| Small SaaS or e-commerce teams | A starting point for automating first-line support |
| Developers and students | A compact example of LangGraph with human approval |

It is not suited, as it stands, to banking, healthcare or other regulated work.

## Architecture

```mermaid
flowchart LR
    U[Dashboard or API client] --> A[FastAPI]
    A --> Q[(Redis: queue and checkpoints)]
    Q --> W[Celery worker]
    W --> G[LangGraph agent]
    G --> L[Groq LLM]
    G --> T[Typed tools]
    G --> P[(Postgres: tickets and step logs)]
    A --> P
    A --> Q
```

### Agent graph

```mermaid
flowchart LR
    S([Ticket]) --> Plan
    Plan -->|refund| Approve
    Plan -->|other tools| Act
    Approve --> Act
    Act --> Reflect
    Reflect -->|weak document answer, one retry| Plan
    Reflect -->|otherwise| E([Reply])
```

### Design decisions

- **The approval rule lives in code, not in the prompt.** The model cannot
  choose to skip it.
- **The approval step has no side effects before it pauses**, because LangGraph
  re-runs that node on resume.
- **State is checkpointed in Redis**, so a paused ticket does not hold a worker.
- **Retries are limited to read-only search**, so bugs and refunds are not repeated.
- **Hybrid search** combines BM25 keywords and embeddings with reciprocal rank fusion.
- **Two run modes:** the full stack, or a single process with memory and SQLite
  for demos.

### Components

| File | Responsibility |
|---|---|
| `api.py` | HTTP endpoints, staff key, dashboard |
| `graph.py` | Plan, approve, act and reflect nodes |
| `tools.py` | Tool schemas and hybrid search |
| `tasks.py` | Background execution and the one-decision lock |
| `db.py` | Tickets and step logs |
| `static/` | Web dashboard |

## Inputs

A ticket is plain text of 1 to 2000 characters.

```json
{"text": "I was charged twice for order A123. Please refund Rs 499."}
```

An approval is `{"approved": true}` or `{"approved": false}`.

| Kind of ticket | Example | Tool | Tool input |
|---|---|---|---|
| Question | How do I reset my password? | `search_help_docs` | `query` |
| Bug | The app crashes when I open my cart | `create_bug_ticket` | `summary`, `severity` (low, medium, high) |
| Refund | Refund Rs 499 for order A123 | `issue_refund` | `order_id`, `amount` (above 0, up to 10000) |
| Anything else | I want to discuss a partnership | `escalate_to_human` | `reason` |

The model chooses the tool, so these are expected routes, not guarantees.
Each ticket gets one action, so send separate issues as separate tickets.

## Outputs

Submitting a ticket returns its ID:

```json
{"ticket_id": "6f1c..."}
```

A refund waiting for approval:

```json
{
  "status": "waiting_for_approval",
  "steps": ["plan"],
  "tool": "issue_refund",
  "action": {"tool": "issue_refund", "args": {"order_id": "A123", "amount": 499}}
}
```

A finished ticket (reply wording will vary):

```json
{
  "status": "done",
  "steps": ["plan", "approval", "act", "reflect"],
  "tool": "issue_refund",
  "reply": "Your refund of Rs 499 for order A123 has been issued."
}
```

The refund above is simulated; no money moves.

| Status | Meaning |
|---|---|
| `queued` | Not started yet, or the ID is unknown |
| `running` | In progress |
| `waiting_for_approval` | Paused for staff |
| `done` | Reply is ready |
| `failed` | A step raised an error; check the logs |
| `lost` | Saved state is gone, for example after a restart in demo mode |

## API

| Method | Path | Staff key |
|---|---|---|
| POST | `/tickets` | No |
| GET | `/tickets/{id}` | No |
| GET | `/tickets` | Yes |
| POST | `/tickets/{id}/approve` | Yes |
| GET | `/tickets/{id}/logs` | Yes |

Send the key in the `X-Admin-Key` header. **If `ADMIN_KEY` is empty, these
routes are open to anyone who can reach the server.** Interactive API docs are
at `/docs`.

## Configuration

| Variable | Purpose | If unset |
|---|---|---|
| `GROQ_API_KEY` | Model access (required) | Tickets fail |
| `GROQ_MODEL` | Model name | `openai/gpt-oss-120b` |
| `ADMIN_KEY` | Protects staff routes | No protection |
| `REDIS_URL` | Queue and checkpoints | In-process memory |
| `DATABASE_URL` | Postgres | SQLite file |
| `SEARCH_MODE` | `keyword` to save memory | Hybrid search |

## Run

**Docker (full stack):** copy `.env.example` to `.env`, add your key, then
`docker compose up --build`.

**Local (single process):**

```bash
pip install -r requirements.txt
uvicorn api:app
```

Open http://localhost:8000.

**Render (demo):** push to GitHub without `.env`, choose New > Blueprint, and
enter `GROQ_API_KEY`. Copy the generated `ADMIN_KEY` from the Environment tab.
The free setup uses keyword search and loses tickets on restart.

## Production readiness

Close these gaps before real use:

| Area | Current state | Needed |
|---|---|---|
| Identity | One shared staff key | User accounts, roles, record of who approved |
| Refund safety | Order ID and amount come from ticket text | Verify against the order system; use idempotency keys |
| Abuse | No rate limit | Per-client limits and quotas |
| Privacy | Ticket text goes to Groq and is stored as is | Redaction, retention policy, consent review |
| Reliability | No automatic job retries or timeouts | Retry policy, stuck-job recovery |
| Data | New database connection per query | Connection pool and migrations |
| Knowledge | Five sample documents in code | Document ingestion and a vector store |
| Quality | No committed test suite | Unit tests and a labelled routing evaluation set |
| Operations | Step logs only | Metrics, tracing and alerts |

The approver is the main safeguard for refunds: check the order and amount in
your own records before approving.
