# Intelligent Incident Management System — Workflow Guide

> A plain-English, step-by-step explanation of how every piece of the system fits together.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Folder Structure](#2-folder-structure)
3. [Technology Choices & Why](#3-technology-choices--why)
4. [Authentication: Gemini API Key vs sweeti.json](#4-authentication-gemini-api-key-vs-sweetijson)
5. [Full Request Lifecycle](#5-full-request-lifecycle)
6. [The Three AI Agents](#6-the-three-ai-agents)
7. [Temporal Workflow Deep-Dive](#7-temporal-workflow-deep-dive)
8. [Database Design](#8-database-design)
9. [API Endpoints](#9-api-endpoints)
10. [How to Run the System](#10-how-to-run-the-system)
11. [Testing with Postman](#11-testing-with-postman)
12. [Fault Tolerance & Resumability](#12-fault-tolerance--resumability)

---

## 1. Project Overview

This system automatically handles incidents in a software infrastructure by:

1. **Ingesting logs** from any service into a PostgreSQL database
2. **Triggering incidents** (manually or automatically) which start an asynchronous AI-driven investigation
3. **Running three AI agents** in sequence via Temporal workflows:
   - **Log Analyzer** → what is in these logs?
   - **Root Cause Analyzer** → why did this happen?
   - **Resolution Suggester** → how do we fix it?
4. **Storing all results** back in the database
5. **Exposing a status API** so Postman (or any client) can poll for results

The system is fully **asynchronous** — triggering an incident returns immediately, and the AI analysis runs in the background. You poll `/incident_status/{id}` to get results.

---

## 2. Folder Structure

```
incident-management/
│
├── main.py                        ← FastAPI app entry point
├── requirements.txt               ← Python dependencies
├── docker-compose.yml             ← Spins up PostgreSQL + Temporal
├── .env.example                   ← Copy to .env and fill in your keys
├── postman_collection.json        ← Import into Postman to test immediately
│
├── config/
│   ├── settings.py                ← All env vars (DATABASE_URL, GEMINI_API_KEY, etc.)
│   └── ai_client.py               ← Builds the LangChain Gemini LLM client
│
├── db/
│   ├── models.py                  ← SQLAlchemy ORM models + DB engine
│   └── repository.py             ← All CRUD operations (no raw SQL elsewhere)
│
├── agents/
│   ├── __init__.py
│   ├── log_analyzer.py            ← Agent 1: Analyzes log patterns
│   ├── root_cause_analyzer.py     ← Agent 2: Identifies root cause
│   └── resolution_suggester.py   ← Agent 3: Suggests resolution + type
│
├── workflows/
│   ├── activities.py              ← Temporal activities (atomic, retriable units)
│   ├── incident_workflow.py       ← Temporal workflow (orchestrator)
│   └── worker.py                  ← Worker process that executes the workflow
│
└── api/
    ├── schemas.py                 ← Pydantic request/response models
    └── routes.py                  ← FastAPI endpoint definitions
```

**Design principle:** each layer talks only to the layer below it.
- `routes.py` → calls `repository.py` and starts Temporal workflow
- `activities.py` → calls `repository.py` and `agents/`
- `agents/` → calls `ai_client.py` only
- `repository.py` → calls `models.py` only

---

## 3. Technology Choices & Why

| Technology | Role | Why chosen |
|---|---|---|
| **FastAPI** | API layer | Async-native, auto-generates OpenAPI docs, Pydantic validation |
| **Temporal** | Workflow orchestration | Durable execution, automatic retries, resumable after crashes |
| **PostgreSQL** | Data persistence | Reliable, supports async via asyncpg, good JSON support |
| **LangChain + Gemini** | AI agents | LangChain provides clean agent abstractions; Gemini is fast & capable |
| **SQLAlchemy async** | ORM | Type-safe, async-native, no raw SQL needed |
| **Pydantic v2** | Validation | Request/response schemas with automatic validation |
| **Docker Compose** | Infrastructure | One command to start Postgres + Temporal |

---

## 4. Authentication: Gemini API Key vs sweeti.json

The system supports **both** Google AI authentication methods. The factory in `config/ai_client.py` detects which to use automatically.

### Option A — Gemini API Key (Recommended, simpler)

```bash
# In .env
GEMINI_API_KEY=AIzaSy...your-key-here
GEMINI_MODEL=gemini-2.0-flash
GEMINI_FALLBACK_MODELS=gemini-1.5-flash,gemini-1.5-pro
```

Get your key at: https://aistudio.google.com/app/apikey

### Option B — GCP Service Account (sweeti.json)

```bash
# In .env
GOOGLE_APPLICATION_CREDENTIALS=./sweeti.json
GCP_PROJECT_ID=your-gcp-project-id
```

Place `sweeti.json` in the root of the project directory.

**How the factory decides:**
```python
# config/ai_client.py
if settings.GOOGLE_APPLICATION_CREDENTIALS:
    # Use sweeti.json → ADC (Application Default Credentials)
    kwargs["project"] = settings.GCP_PROJECT_ID
else:
    # Use GEMINI_API_KEY directly
    kwargs["google_api_key"] = settings.GEMINI_API_KEY
```

Both produce the same `ChatGoogleGenerativeAI` LangChain object. The rest of the system doesn't know or care which was used.

---

## 5. Full Request Lifecycle

Here is what happens, end-to-end, when you trigger an incident:

```
POSTMAN                    FastAPI                  PostgreSQL           Temporal            AI Agents
  │                           │                         │                   │                   │
  │── POST /ingest_logs ──────►│                         │                   │                   │
  │                           │── INSERT log_entries ──►│                   │                   │
  │◄── 201 {log_ids} ─────────│                         │                   │                   │
  │                           │                         │                   │                   │
  │── POST /trigger_incident ─►│                         │                   │                   │
  │                           │── INSERT incidents ─────►│                   │                   │
  │                           │── start_workflow() ─────────────────────────►│                   │
  │◄── 202 {incident_id} ──────│                         │                   │                   │
  │                           │                         │                   │                   │
  │                           │                  ┌──────────────────────────┤                   │
  │                           │                  │   TEMPORAL WORKFLOW       │                   │
  │                           │                  │   (runs asynchronously)   │                   │
  │                           │                  │                           │                   │
  │                           │                  │── UPDATE status=ANALYZING►│                   │
  │                           │                  │── SELECT log_entries ─────►│                   │
  │                           │                  │                           │── analyze() ──────►│
  │                           │                  │                           │◄── log_analysis ──│
  │                           │                  │                           │── identify() ─────►│
  │                           │                  │                           │◄── root_cause ────│
  │                           │                  │                           │── suggest() ──────►│
  │                           │                  │                           │◄── resolution ────│
  │                           │                  │── UPDATE incidents ────────►│                   │
  │                           │                  │   (analysis+status=RESOLVED)│                 │
  │                           │                  └──────────────────────────┘                   │
  │                           │                         │                   │                   │
  │── GET /incident_status ───►│                         │                   │                   │
  │                           │── SELECT incidents ─────►│                   │                   │
  │◄── 200 {full results} ─────│                         │                   │                   │
```

The key insight: **the API returns at step 202 (immediately)**. The whole AI pipeline runs in Temporal in the background. You poll `/incident_status` to see results.

---

## 6. The Three AI Agents

All agents live in `agents/` and are called independently by Temporal activities.

### Agent 1: LogAnalyzerAgent (`agents/log_analyzer.py`)

**Input:** list of log entries (level, message, timestamp)  
**Output:** Markdown analysis with Summary, Key Anomalies, Error Timeline

```
Role: Senior SRE analyzing raw logs
Focus: Pattern detection, anomaly identification, critical log highlighting
Temperature: 0.1 (very deterministic — we want facts, not creativity)
```

### Agent 2: RootCauseAnalyzerAgent (`agents/root_cause_analyzer.py`)

**Input:** incident title + service name + Agent 1's output  
**Output:** Root Cause, Contributing Factors, Confidence Level, Evidence

```
Role: Senior infrastructure engineer doing RCA
Methodology: Internally uses 5-Whys, presents only conclusion
Temperature: 0.1 (same reasoning — RCA should be logical)
```

### Agent 3: ResolutionSuggesterAgent (`agents/resolution_suggester.py`)

**Input:** incident title + service name + Agent 1 output + Agent 2 output  
**Output:** Resolution Plan, Immediate Actions, Preventive Measures  
**Special output:** `resolution_status` = `AUTO_RESOLVED` or `MANUAL_REQUIRED`

```
Role: DevOps engineer planning the fix
Temperature: 0.3 (slightly more creative — solutions can be flexible)
```

The `resolution_status` field is important:
- `AUTO_RESOLVED` → the fix is simple, safe, and reversible (e.g., "restart the service")
- `MANUAL_REQUIRED` → complex or risky, needs human judgment (e.g., "database migration")

---

## 7. Temporal Workflow Deep-Dive

### What is Temporal?

Temporal is a **durable execution** platform. Think of it as a workflow engine where:
- Every step is recorded in an event log
- If the worker crashes mid-workflow, it **resumes from where it stopped** when restarted
- Each activity can be retried independently with exponential backoff

### Workflow vs Activity

| Concept | File | Purpose |
|---|---|---|
| **Workflow** | `workflows/incident_workflow.py` | The orchestrator — decides what runs in what order |
| **Activity** | `workflows/activities.py` | The individual tasks — each one is atomic and retriable |
| **Worker** | `workflows/worker.py` | The process that executes both |

### Activity Definitions

```python
# workflows/activities.py

fetch_logs_activity(service_name)
    → Queries PostgreSQL for recent logs
    → Returns list[dict] (serializable for Temporal)

analyze_logs_activity(service_name, log_entries)
    → Calls LogAnalyzerAgent.analyze()
    → Returns markdown string

identify_root_cause_activity(incident_title, service_name, log_analysis)
    → Calls RootCauseAnalyzerAgent.identify()
    → Returns markdown string

suggest_resolution_activity(incident_title, service_name, log_analysis, root_cause)
    → Calls ResolutionSuggesterAgent.suggest()
    → Returns {"resolution": str, "resolution_status": str}

save_results_activity(incident_id, log_analysis, root_cause, resolution, resolution_status)
    → Writes all results to PostgreSQL
    → Sets status = RESOLVED

update_incident_status_activity(incident_id, status)
    → Simple status update (OPEN → ANALYZING → RESOLVED/FAILED)
```

### Retry Policies

```python
DEFAULT_RETRY = RetryPolicy(
    initial_interval=5s, backoff=2x, max_interval=2min, max_attempts=3
)

AI_RETRY = RetryPolicy(
    initial_interval=10s, backoff=2x, max_interval=5min, max_attempts=4
)
# AI calls get more retries because API rate limits / timeouts are common
```

### Workflow State Machine

```
         trigger_incident()
               │
               ▼
            [OPEN]
               │
               ▼ update_incident_status
          [ANALYZING]
               │
         ┌─────┼─────────────────┐
         │     │                 │
         ▼     ▼                 ▼
    fetch_logs analyze_logs  root_cause
         │     │                 │
         └─────┼─────────────────┘
               │
               ▼
          resolution
               │
        ┌──────┴──────┐
        ▼             ▼
   [RESOLVED]      [FAILED]
  (happy path)  (any error after retries)
```

---

## 8. Database Design

### Table: `log_entries`

Stores raw log lines ingested via `/ingest_logs`.

| Column | Type | Description |
|---|---|---|
| `id` | UUID | Primary key |
| `service_name` | VARCHAR | Which service sent this log |
| `level` | ENUM | DEBUG/INFO/WARNING/ERROR/CRITICAL |
| `message` | TEXT | The log message |
| `raw_payload` | TEXT | Optional: full JSON payload |
| `timestamp` | TIMESTAMPTZ | When the log event occurred |
| `created_at` | TIMESTAMPTZ | When it was ingested |

### Table: `incidents`

One row per incident. Gets updated progressively as the workflow runs.

| Column | Type | Description |
|---|---|---|
| `id` | UUID | Primary key |
| `title` | VARCHAR | Human-readable incident title |
| `severity` | ENUM | LOW/MEDIUM/HIGH/CRITICAL |
| `status` | ENUM | OPEN→ANALYZING→RESOLVED/FAILED |
| `service_name` | VARCHAR | Which service is affected |
| `workflow_id` | VARCHAR | Temporal workflow ID (unique) |
| `log_entry_id` | UUID (FK) | Optional: the triggering log entry |
| `log_analysis` | TEXT | Output from LogAnalyzerAgent |
| `root_cause` | TEXT | Output from RootCauseAnalyzerAgent |
| `resolution` | TEXT | Output from ResolutionSuggesterAgent |
| `resolution_status` | VARCHAR | AUTO_RESOLVED or MANUAL_REQUIRED |
| `created_at` | TIMESTAMPTZ | When incident was created |
| `updated_at` | TIMESTAMPTZ | Last update (auto-updated) |

### Repository Pattern

All DB access goes through `db/repository.py`:
- `LogRepository` — handles log_entries table
- `IncidentRepository` — handles incidents table

No agent, workflow, or route writes raw SQL. This keeps database logic centralized and testable.

---

## 9. API Endpoints

### `POST /ingest_logs`

Ingest one or many log lines.

**Request:**
```json
{
  "logs": [
    {
      "service_name": "payment-service",
      "level": "ERROR",
      "message": "DB connection pool exhausted"
    }
  ]
}
```

**Response (201):**
```json
{ "ingested": 1, "log_ids": ["uuid-..."] }
```

---

### `POST /trigger_incident`

Start an incident and launch the AI workflow.

**Request:**
```json
{
  "title": "Payment service DB pool exhausted",
  "service_name": "payment-service",
  "severity": "CRITICAL"
}
```

**Response (202):**
```json
{
  "incident_id": "uuid-...",
  "workflow_id": "incident-uuid-...",
  "status": "OPEN",
  "message": "Incident created. AI analysis workflow started asynchronously."
}
```

---

### `GET /incident_status/{incident_id}`

Poll for results. Call this repeatedly until `status` = `RESOLVED` or `FAILED`.

**Response (200) — while analyzing:**
```json
{
  "incident_id": "uuid-...",
  "status": "ANALYZING",
  "log_analysis": null,
  "root_cause": null,
  "resolution": null
}
```

**Response (200) — after resolution:**
```json
{
  "incident_id": "uuid-...",
  "status": "RESOLVED",
  "resolution_status": "AUTO_RESOLVED",
  "log_analysis": "## Summary\nThe payment service experienced...",
  "root_cause": "## Root Cause\nDB connection pool exhaustion caused by...",
  "resolution": "## Resolution Plan\nRestart connection pooler and..."
}
```

---

### `GET /incidents`

List all incidents (most recent first, limit 50).

---

## 10. How to Run the System

### Prerequisites
- Docker + Docker Compose
- Python 3.11+
- A Gemini API key (or sweeti.json)

### Step 1: Start Infrastructure

```bash
cd incident-management
docker-compose up -d
```

This starts:
- PostgreSQL on `localhost:5433`
- Temporal on `localhost:7233`
- Temporal Web UI on `http://localhost:8080`

### Step 2: Configure Environment

```bash
cp .env.example .env
# Edit .env — fill in GEMINI_API_KEY (or GOOGLE_APPLICATION_CREDENTIALS)
```

### Step 3: Install Dependencies

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Step 4: Start the Temporal Worker

```bash
# Terminal 1
python -m workflows.worker
```

You should see: `✅ Worker started. Listening for tasks…`

### Step 5: Start the API Server

```bash
# Terminal 2
uvicorn main:app --reload --port 8000
```

API is now at `http://localhost:8000`  
Docs at `http://localhost:8000/docs`

---

## 11. Testing with Postman

1. Import `postman_collection.json` into Postman
2. The base URL is pre-set to `http://localhost:8000`
3. Run in order:

| Step | Request | What to check |
|---|---|---|
| 1 | **Ingest Logs** | `status: 201`, `ingested: 5` |
| 2 | **Trigger Incident** | `status: 202`, copy `incident_id` |
| 3 | **Check Status** | Repeat every 10s until `status: RESOLVED` |
| 4 | **List Incidents** | See all incidents |

Typical resolution time: **20–60 seconds** (3 sequential AI calls + DB operations).

---

## 12. Fault Tolerance & Resumability

### What happens if the API server crashes?

The Temporal workflow keeps running. The worker holds the execution state. When the API comes back up, existing workflows are unaffected.

### What happens if the Temporal worker crashes mid-workflow?

Temporal persists every activity result. When the worker restarts, the workflow **replays** completed activities (from the event log, not by re-executing them) and **resumes from the last incomplete activity**.

Example: If the worker crashes after `analyze_logs_activity` completes but before `identify_root_cause_activity` runs, on restart it will:
1. Replay `fetch_logs_activity` result (no DB call — from history)
2. Replay `analyze_logs_activity` result (no AI call — from history)
3. Actually execute `identify_root_cause_activity` from scratch

### What happens if an AI call fails?

The `AI_RETRY` policy retries up to 4 times with exponential backoff (10s → 20s → 40s → 80s). This handles:
- Gemini API rate limits
- Transient network errors
- Temporary model overload

### What happens if all retries are exhausted?

The workflow catches the `ActivityError`, marks the incident as `FAILED` in the database, and the Temporal workflow terminates with an error. You can see the full failure trace in the Temporal Web UI at `http://localhost:8080`.

---

*Built with FastAPI · Temporal · LangChain · Gemini · PostgreSQL*
