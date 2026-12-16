# Production: setup, safety and go-live

Everything here is a person's job in Railway, Conekta and the DNS provider. The code is ready for it. Nothing in this file contains a secret value; values go only into Railway variables.

## What the code already does
- **Fails closed.** With `DJANGO_DEBUG` off (the default) the server refuses to start without `DJANGO_SECRET_KEY` and `DATABASE_URL`.
- **HTTPS everywhere.** Secure cookies, redirect to HTTPS (the health check is exempt), HSTS for 30 days, no content sniffing, no framing, `same-origin` referrer and opener policy. `python manage.py check --deploy` reports no issues (two checks are silenced on purpose: HSTS subdomains and preload; see "Raising HSTS").
- **Hosts and origins are lists you set.** `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS`. No wildcard.
- **Rate limits** (per minute; all editable by variable where noted): login 10, sign-up 5, email confirmation and password reset 3, token refresh 10, invoices 30, viewer portal 120, exports 10, Conekta webhook 600, other anonymous 120, other signed-in 900. Limits use Django's cache. With more than one instance, set up a shared cache (Redis) or the limits apply per instance.
- **Size limits.** Request bodies over 6 MB are refused (`DATA_UPLOAD_MAX_MEMORY_SIZE`); photos are also checked and shrunk by the upload endpoint.
- **Admin address.** Set `DJANGO_ADMIN_URL` to something not guessable (for example `gestion-7f3k/`). Default is `admin/`.
- **Errors.** If `SENTRY_DSN` is set, errors go to Sentry with no personal data (`send_default_pii` off, no performance tracing). If not set, nothing happens.
- **Logs.** One line per event: time, level, source, message. SQL is never logged. The only application log call records the name of a push event, never a token or a person. Do not add logging of request bodies, headers, tokens, CLABEs, RFCs or card data.
- **Health.** `GET /api/health/` answers `{"status","database"}` to anyone. A signed-in staff member also gets `migraciones_pendientes` and `version` (the first 7 characters of the commit).
- **Audit trail.** `AuditoriaLog` rows cannot be changed or deleted, one by one or in bulk, and the admin offers no add, change or delete. A test fails if any foreign key outside a short reviewed list is not `PROTECT`, so orders, money, payouts, invoices and people cannot be removed by a cascade.

## Check before every deploy
Run these against the production variables (Railway shell, or locally with the same variables):

```
python manage.py check --deploy
python manage.py verificar_produccion --estricto
```

`verificar_produccion` lists each required variable as present or missing, never its value, and flags unsafe switches (debug, demo seed, Conekta smoke test, `falso` invoicing provider, a Facturapi test key, a short or repetitive secret key). `--estricto` exits with an error if anything is missing or unsafe, so it can gate a deploy.

## Create the production environment in Railway
1. **Separate environment.** In the TOWZ project, add an environment named `production` (not a copy of staging's data). Staging stays as it is.
2. **PostgreSQL.** Add a PostgreSQL service in `production`. Choose the region closest to Monterrey that Railway offers (US West or US Central, as for staging). Reference its connection string from the backend as `DATABASE_URL`.
3. **Bucket.** Add a private bucket in `production`, separate from staging's. Set the five `ARCHIVOS_*` variables.
4. **Backend service.** Deploy `rzc96/towz-backend` branch `main`. Railway builds the Dockerfile. On every start the container runs the migrations, then `bootstrap_superusuario`, then gunicorn. Use **one instance** at first: migrations run on start, and two instances starting together can race. If you later scale out, run `python manage.py migrate` as a pre-deploy step and keep the start command to gunicorn only.
5. **Health check.** Path `/api/health/`. Add `healthcheck.railway.app` is already allowed.
6. **Domain.** Generate a Railway domain first, then add the custom domain (for example `api.towz.mx`) and the DNS record Railway shows. Put the final domain in `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`.
7. **Front ends.** Three services (Cliente, Drive, Central) as in staging, with `VITE_API_URL` pointing at the production backend, each on its own domain. Put the three addresses in `CORS_ALLOWED_ORIGINS` and `URL_APP_CLIENTE` and the other `URL_APP_*`.
8. **Weekly payouts.** Follow "Scheduling on Railway" in [`payouts.md`](payouts.md) inside the `production` environment.
9. **First superuser, with no password in the repo.** Set `BOOTSTRAP_SUPERUSER_EMAIL` and `BOOTSTRAP_SUPERUSER_PASSWORD` (a long random password made in a password manager) for the first deploy only. Log in, confirm it works, then **delete `BOOTSTRAP_SUPERUSER_PASSWORD`** and redeploy. Create any second superuser from inside the app.
10. **Conekta live.** After Conekta approves the account: put the live private key in `CONEKTA_PRIVATE_KEY` and the live public key in `CONEKTA_PUBLIC_KEY`, set `CONEKTA_WEBHOOK_TOKEN` to a long random value, and in Conekta's live dashboard add the webhook `https://<api-domain>/api/pagos/conekta/webhook/?t=<that token>` with the order events. Keep `CONEKTA_SMOKE_TEST` off. Do one small real card payment and refund before announcing.
11. **Invoicing.** `CFDI_PROVEEDOR=facturapi`, a **live** `FACTURAPI_API_KEY` (not `sk_test_`), after the issuer's fiscal data and CSD files are loaded in Facturapi's own dashboard and the accountant has answered the open questions in [`integrations.md`](integrations.md).
12. **Email, push, social login.** Set the `EMAIL_*` variables and `DEFAULT_FROM_EMAIL` once the domain and provider exist; `PUSH_PROVEEDOR=fcm` with the Firebase credentials; `GOOGLE_CLIENT_IDS`, `FACEBOOK_APP_ID`, `FACEBOOK_APP_SECRET`. Each stays off until its variables are set.
13. **Never set in production:** `DJANGO_DEBUG=true`, `DEMO_SEED`, `DEMO_RESET`, `CONEKTA_SMOKE_TEST`, `DJANGO_SECURE_SSL_REDIRECT=false`, `CFDI_PROVEEDOR=falso`. `API_DOCS=true` is allowed if you want the API reference public; leave it off otherwise.

## Variables
Secret means: Railway variable only, never in chat, a file, an image or a commit. Rotate it if it ever appears in one.

| Variable | Secret | Notes |
|---|---|---|
| `DJANGO_SECRET_KEY` | yes | 50+ characters, random. Changing it signs everyone out. |
| `DATABASE_URL` | yes | Reference the PostgreSQL service. |
| `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS` | no | Comma-separated, no spaces, no trailing slash on origins. |
| `URL_APP_CLIENTE` (and the other `URL_APP_*`) | no | Where email links point. |
| `DJANGO_ADMIN_URL` | no | Not guessable, ends with `/`. |
| `CONEKTA_PRIVATE_KEY`, `CONEKTA_WEBHOOK_TOKEN` | yes | |
| `CONEKTA_PUBLIC_KEY` | no | Goes to the browser by design. |
| `ARCHIVOS_ACCESS_KEY_ID`, `ARCHIVOS_SECRET_ACCESS_KEY` | yes | |
| `ARCHIVOS_BUCKET`, `ARCHIVOS_ENDPOINT_URL`, `ARCHIVOS_REGION` | no | |
| `EMAIL_HOST_PASSWORD` | yes | The other `EMAIL_*` are not secret. |
| `FACTURAPI_API_KEY` | yes | Live key only in production. |
| `FCM_*` credentials | yes | The service-account JSON never goes in the repo. |
| `GOOGLE_CLIENT_IDS`, `FACEBOOK_APP_ID` | no | |
| `FACEBOOK_APP_SECRET` | yes | |
| `SENTRY_DSN` | treat as secret | Optional. |
| `BOOTSTRAP_SUPERUSER_PASSWORD` | yes | First deploy only, then delete. |
| `WEB_CONCURRENCY`, `GUNICORN_TIMEOUT`, `GUNICORN_MAX_REQUESTS`, `LOG_LEVEL`, `THROTTLE_*`, `DATA_UPLOAD_MAX_MEMORY_SIZE` | no | Tuning; defaults are fine to start. |

## Data safety
**Backups (Railway PostgreSQL).** Backups are the first thing to settle, since orders, money and invoices cannot be recreated.
1. In the production PostgreSQL service, turn on Railway's scheduled backups if the plan offers them, and note how many days they keep.
2. Independently of Railway, keep a nightly `pg_dump` in a **different** private bucket (not the photos bucket) with at least 30 days of history. A second Railway cron service running `pg_dump "$DATABASE_URL" | gzip` and uploading the file is enough.
3. **Test a restore** into a scratch database before go-live and once a quarter. A backup never restored is a guess.
4. Photos and signatures are kept for life. The bucket is not versioned by default; ask Railway or turn on the bucket's versioning if available.

**Audit trail.** The application refuses to change or delete audit rows. A database administrator still could. If the manager wants that closed too, ask a DBA to add a trigger or a restricted database role without UPDATE or DELETE on `audit_auditorialog`. That is optional and not done. The audit foreign key to the user is `SET_NULL` on purpose: deleting a user must not delete history.

**Personal data.** Never log or send to Sentry: tokens, passwords, card data (the server only ever sees Conekta's one-use token), CLABEs, RFCs, phone numbers or photos. Photo addresses are random and unguessable but public to anyone who holds them, like the tracking link.

## Rollback
- **Code.** In Railway, open the backend's Deployments, pick the last good deployment and redeploy it.
- **Migrations.** Most are additive, so rolling the code back is safe. If a migration changed or removed something, restore from a backup taken just before the deploy. Take a manual backup before any deploy that includes a migration.
- **Switching a feature off.** Each outside service turns off by removing its variables (Facturapi, push, social login, email). Cash can be switched off for everyone from the superuser Panel.

## Raising HSTS
HSTS starts at 30 days (`DJANGO_HSTS_SECONDS=2592000`). Once the production domain has worked with HTTPS for a month, raise it to a year (`31536000`). Turn on `DJANGO_HSTS_SUBDOMAINS` only if every subdomain of the domain serves HTTPS.

## Go-live checklist
- [ ] `check --deploy` and `verificar_produccion --estricto` are clean against production variables
- [ ] Production database and bucket are separate from staging's
- [ ] One backend instance running, migrations applied, health shows `migraciones_pendientes: 0`
- [ ] Superuser created, `BOOTSTRAP_SUPERUSER_PASSWORD` deleted, second superuser exists
- [ ] Backups on, second off-Railway dump running, one restore tested
- [ ] Domains and HTTPS working for the API and the three apps; CORS lists exactly those three
- [ ] Conekta live keys set, webhook added with its token, one real small payment captured and refunded
- [ ] Weekly payout cron created and a `--simular` run checked
- [ ] Invoicing live key set and one real invoice issued and cancelled (after the accountant's answers)
- [ ] Email provider working: sign-up confirmation and password reset links tested end to end
- [ ] Demo data, smoke test and test invoicing provider are off
- [ ] Sentry (or another error monitor) receiving a test error
- [ ] Manager's answers recorded for the open items in [`development-decisions.md`](development-decisions.md)

## Scheduled jobs (Railway cron services)

Create two extra services from the same repo and Dockerfile, each with **Cron Schedule** set and a custom start command, and
the same variables as the backend (reference them from the backend service):

| Service | Cron schedule (UTC) | Start command |
|---|---|---|
| `tareas-frecuentes` | `*/5 * * * *` | `python manage.py tareas_programadas --frecuencia frecuente` |
| `tareas-diarias` | `0 12 * * *` (6 am Monterrey) | `python manage.py tareas_programadas --frecuencia diaria` |

- **frecuente:** retries card captures and releases that failed, and tells the operators each search ring has newly reached.
- **diaria:** creates the weekly owner payouts (unique per owner and week, so running daily is safe), and from the 1st to the 5th
  of the month stamps the monthly global invoice, only if `CFDI_PROVEEDOR` is set. Run it by hand first with `python manage.py generar_factura_global --simular`.
- A task that fails never stops the others, and the service exits with an error so the run shows red in Railway.
- Railway cron times are UTC, and it will not start a run while the previous one is still running.

## Nightly database backup

`python manage.py respaldar_db` runs `pg_dump` (custom format) and uploads it to the private files bucket under `respaldos/`; copies older than 14 days are deleted (`--conservar-dias`).

- Cron service in Railway: same repo and variables as the backend, start command `python manage.py respaldar_db`, schedule `0 9 * * *` (UTC, 03:00 Monterrey).
- The image installs `postgresql-client`; its major version must be at least that of Railway's Postgres, otherwise `pg_dump` refuses. Check with `pg_dump --version` and the database's version.
- The dump holds personal data. Keep the bucket private.
- Restore into an empty database with `pg_restore --no-owner -d "$DATABASE_URL" respaldo.dump`. Practise a restore once into a throwaway database before relying on this.
- Not run against the real Railway bucket or database yet; the tests mock `pg_dump`.
