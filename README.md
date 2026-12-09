# TOWZ backend

Django, PostgreSQL and Docker backend for the three TOWZ apps (Cliente, Drive, Central), deployed on Railway.

## Documentation

| Document | What it covers |
|---|---|
| [`docs/business-rules.md`](docs/business-rules.md) | The manager's official rules: price, split, dispatch, folios, statuses, roles, invoicing, data. Wins over the designer's older documents. |
| [`docs/data-model.md`](docs/data-model.md) | Tables, differences from the designer's schema, assumptions, and the pricing code. Diagrams in `docs/diagrams/`. |
| [`docs/auth.md`](docs/auth.md) | Login, email confirmation, social login, roles, directory, settings needed. |
| [`docs/orders.md`](docs/orders.md) | Order flow: quote, dispatch, handshake, statuses, cancellation, cash, gaps. |
| [`docs/payments.md`](docs/payments.md) | Conekta card payments: hold, capture, release, refund, webhook, what is still unverified. |
| [files](docs/files.md) | Photo upload and storage setup. |
| [`docs/catalogs.md`](docs/catalogs.md) | Vehicle catalog: data, endpoints, how Central edits it. |
| [`docs/integrations.md`](docs/integrations.md) | Social login, CFDI invoicing, push notifications and email: what is built, and what each account needs. |
| [`docs/mobile.md`](docs/mobile.md) | Android wrappers for Drive and Cliente (Capacitor): build a debug APK, background location, offline queue, push registration, Play Console and Firebase requirements. |
| [`docs/production.md`](docs/production.md) | Production hardening, the Railway steps for a production environment, variables, backups, rollback and the go-live checklist. |
| [`docs/development-decisions.md`](docs/development-decisions.md) | Decisions taken in the review, and what is still open. |

The API reference is generated from the code: `/api/schema/` (OpenAPI) and `/api/docs/` (browsable; on in debug, or set `API_DOCS=true`).

## Layout

`apps/accounts` (organizations, users, login), `apps/catalogs` (tariffs and every editable setting), `apps/fleet` (units, GPS trail), `apps/orders` (orders, evidence, chat, folios, pricing), `apps/billing` (CFDI, cash account, payouts), `apps/notifications` (push devices and sending), `apps/audit` (audit log), `apps/core` (health check).

Every rate, percentage, window and list is stored in a table that admins edit; none is hardcoded.

## Run locally

```bash
cp .env.example .env            # then fill in what you need
docker compose up --build       # API on http://localhost:8000, health at /api/health/
```

Without Docker: `pip install -r requirements.txt`, set `DJANGO_DEBUG=true` (uses SQLite) or `DATABASE_URL` (PostgreSQL), then `python manage.py migrate && python manage.py runserver`.

## Tests

CI runs them against PostgreSQL on every push.

```bash
python manage.py test
```

## Deploy

Railway builds the `Dockerfile`, runs migrations on start, and checks `/api/health/`. Settings come from environment variables (see `.env.example`); outside debug the app refuses to start without `DJANGO_SECRET_KEY` and `DATABASE_URL`. Never commit `.env`.
- [Demo on Railway](docs/demo.md): variables, demo accounts and the demo story.
