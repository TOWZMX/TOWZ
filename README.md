# TOWZ backend

Backend for the TOWZ on-demand tow-truck platform (Nuevo León, México). It serves three web apps (Cliente, Drive, Central) kept in the separate `towz-frontend` repository.

## Status

Skeleton only: a Django project with a health check and automatic tests. No business features yet. Decisions taken so far are in [`docs/development-decisions.md`](docs/development-decisions.md).

## Stack

Python 3.13, Django 5.2 with Django REST Framework, PostgreSQL, Docker, Railway (staging and production). Redis and real-time support are added when a feature needs them. This is a working plan, confirmed as the game plan is agreed.

## Run locally

With Docker:

```bash
cp .env.example .env        # set DJANGO_DEBUG=true for local work
docker compose up --build   # API on http://localhost:8000/api/health/
```

Without Docker (SQLite, for quick checks only; use PostgreSQL for anything real):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DJANGO_DEBUG=true
python manage.py migrate
python manage.py runserver
```

Tests (CI runs them against PostgreSQL):

```bash
python manage.py test
```

## Endpoints

- `GET /api/health/`: liveness and database check. Public. Railway uses it as its health check.
- `GET /api/schema/`: OpenAPI schema.
- `/admin/`: Django admin.

## Configuration

Everything comes from environment variables, listed in `.env.example`. Outside debug mode the app refuses to start without `DJANGO_SECRET_KEY` and `DATABASE_URL`.

## Deploying to Railway

The `Dockerfile` and `railway.json` are ready. On first deploy, connect this repository to a Railway service, add the PostgreSQL service's `DATABASE_URL`, and set `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS` for each environment. The container applies migrations on start.

## Rules

- Never commit secrets (keys, passwords, certificates, `.env` files). Configuration comes from environment variables.
- Certificates and keys for invoicing (CSD, `.cer`, `.key`) are never stored in this repository.
- Demo and seed data is for local and QA environments only, never production.
