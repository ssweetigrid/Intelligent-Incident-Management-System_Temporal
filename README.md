# 🚨 Intelligent Incident Management System

AI-powered incident management using **FastAPI + Temporal + LangChain + Gemini + PostgreSQL**.

## Quick Start

```bash
# 1. Start infrastructure
docker-compose up -d

# 2. Configure
cp .env.example .env
#    → Set GEMINI_API_KEY  (or GOOGLE_APPLICATION_CREDENTIALS=./sweeti.json)

# 3. Install dependencies
pip install -r requirements.txt

# 4. Start worker (Terminal 1)
python -m workflows.worker

# 5. Start API (Terminal 2)
uvicorn main:app --reload --port 8000
```

**API Docs:** http://localhost:8000/docs  
**Temporal UI:** http://localhost:8080

## Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/ingest_logs` | Ingest log entries |
| `POST` | `/trigger_incident` | Start AI analysis workflow |
| `GET` | `/incident_status/{id}` | Poll for results |
| `GET` | `/incidents` | List all incidents |

See `workflow.md` for the full system walkthrough.
