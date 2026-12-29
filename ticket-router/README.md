# Switchyard: support ticket router

LangChain, LangGraph and Groq, with a web dashboard.
Flow: plan -> (human approval for refunds) -> act -> reflect

## Run with Docker (full stack)

1. Copy `.env.example` to `.env` and add your Groq key
2. `docker compose up --build`
3. Open http://localhost:8000

Includes Redis, Celery and Postgres. The port is open to your computer only.

## Run without Docker (quickest)

    pip install -r requirements.txt
    uvicorn api:app

Uses memory and SQLite instead of Redis, Celery and Postgres.

## Put it online (Render, free plan)

1. Push this folder to a new GitHub repository (never commit `.env`)
2. On render.com choose New > Blueprint and select the repository
3. Enter your `GROQ_API_KEY` when asked
4. Copy `ADMIN_KEY` from the service's Environment tab and use it as the
   staff key on the site

The free setup is for demos: one process, keyword-only search, and tickets are
lost when the service restarts or sleeps.

## Limits

Refunds and bug filing are simulated. Anyone with the link can submit tickets
and use your Groq quota. Only the staff key protects approvals and history.
