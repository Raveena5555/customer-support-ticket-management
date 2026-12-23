# AI Customer Support Ticket Management API

FastAPI backend where customers raise support tickets, AI auto-triages them (category, priority, sentiment),
agents work them (assign, comment, resolve), and admins see analytics.

## Features
- JWT auth, roles: `customer`, `agent`, `admin`
- Ticket CRUD, comments (with staff-only internal notes), assignment
- AI triage in a background task, AI summary, AI reply suggestion, duplicate detection
- Filtering, search, sorting, pagination
- Analytics overview, rate limiting, timing middleware, global error handler
- pytest suite, Docker + Postgres

## Quick start (local, SQLite)
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # edit SECRET_KEY, optionally add LLM_API_KEY
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/docs

Default admin (seeded on startup): `admin@example.com` / `Admin12345`

## Load sample data
```bash
python -m scripts.load_dataset data/sample_tickets.csv
# bigger dataset (Kaggle / Bitext CSV), let the AI label them:
python -m scripts.load_dataset data/customer_support_tickets.csv --limit 500 --triage
```

## Run tests
```bash
pytest -q
```

## Docker (Postgres)
```bash
cp .env.example .env
docker compose up --build
```

## Using a real LLM
Set in `.env` (any OpenAI-compatible provider):
```
LLM_API_KEY=your_key
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=llama-3.3-70b-versatile
```
Without a key the app uses rule-based triage, so everything still works.

## Email notifications
Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_FROM` in `.env` (see `.env.example`).
Without `SMTP_HOST`, notifications are only written to the log.

## Demo flow (Swagger UI)
1. `POST /auth/register` as a customer, then click **Authorize** and log in
2. `POST /tickets` with "I was charged twice, please refund" -> category=billing, priority=high (AI)
3. Log in as admin, `GET /auth/users`, `PATCH /auth/users/{id}/role` to make an agent
4. As agent: `PATCH /tickets/{id}/assign`, `POST /tickets/{id}/suggest-reply`, `GET /tickets/{id}/summary`
5. `PATCH /tickets/{id}` status=resolved, then `GET /analytics/overview`

## Endpoints
| Method | Path | Who |
|---|---|---|
| POST | /auth/register, /auth/login | public |
| GET | /auth/me | any user |
| GET | /auth/users, PATCH /auth/users/{id}/role | admin |
| POST | /tickets | customer+ |
| GET | /tickets (filters: status, priority, category, assignee_id, q, sort, page, size) | any (customers see own) |
| GET | /tickets/{id} | owner or staff |
| PATCH | /tickets/{id}, /tickets/{id}/assign | staff |
| DELETE | /tickets/{id} | admin |
| POST/GET | /tickets/{id}/comments | owner or staff |
| GET | /tickets/{id}/summary | owner or staff |
| POST | /tickets/{id}/suggest-reply | staff |
| GET | /tickets/{id}/similar | staff |
| GET | /analytics/overview | staff |
| GET | /tickets/{id}/history | owner (status changes only) or staff |

## Project structure
```
app/
  main.py          app, lifespan, middleware, routers
  config.py        settings from .env
  database.py      engine, session, get_db
  models.py        User, Ticket, Comment + enums
  schemas.py       Pydantic models
  security.py      password hashing, JWT
  deps.py          current user, role checks, rate limiter
  routers/         auth.py, tickets.py, analytics.py
  services/        ai_service.py
scripts/load_dataset.py
tests/
```

## Next steps (stretch goals)
Alembic migrations, async SQLAlchemy, WebSocket live updates, embeddings-based duplicate detection,
RAG suggested replies from past resolved tickets, Redis rate limiting, CI with GitHub Actions.
