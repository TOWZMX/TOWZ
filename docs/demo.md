# Demo on Railway (staging)

Runbook for the screen recording. Everything here is staging only. Remove the demo variables afterwards.

## What runs where

| Service | Repo / root directory | Public variable (build time) |
|---|---|---|
| Backend | `rzc96/towz-backend` | see below |
| Cliente | `rzc96/towz-frontend`, `apps/cliente` | `VITE_API_URL` = backend address |
| Drive | `rzc96/towz-frontend`, `apps/drive` | `VITE_API_URL` = backend address |
| Central | `rzc96/towz-frontend`, `apps/central` | `VITE_API_URL` = backend address, `VITE_CLIENTE_URL` = Cliente address |

Frontend variables are baked into the build: after changing one, redeploy that service.

## Backend variables for the demo

- `CORS_ALLOWED_ORIGINS`: the three app addresses, comma separated, no trailing slash, no spaces.
- `URL_APP_CLIENTE`: the Cliente address. It builds the tracking link Central gives to phone callers and the email confirmation link.
- `DEMO_SEED=true` and `DEMO_PASSWORD`: with both set, every start creates or refreshes the demo accounts (`seed_demo`). Remove both when the demo is over.
- `ARCHIVOS_*`: the five bucket variables (photo upload). Without them Drive cannot finish a trip.

## Demo accounts (all share `DEMO_PASSWORD`)

| Account | App | Role |
|---|---|---|
| `cliente@demo.towz` | Cliente | client |
| `operador@demo.towz` | Drive | driver of unit D01 (type A) |
| `socio@demo.towz` | Drive | fleet owner "Grúas Demo MTY" (pays its driver 40% of the owner share) |
| `admin@demo.towz` | Central | admin |
| `cabina@demo.towz` | Central | call center |

## The story (about 5 minutes)

1. Cliente: log in, pick the destination, see the price, request.
2. Drive (phone or a second window): driver is "Disponible", the offer appears with the driver's pay, accept.
3. Cliente shows the unit approaching with the folio.
4. Drive: arrive, maneuver form, 5 photos, signature, start trip, arrive, lower the vehicle, conclude.
5. Cliente: rate the service.
6. Central: Órdenes shows the trip with the split; Efectivo shows what the owner owes TOWZ.
7. Central: "Orden por teléfono" for a caller without an account; open the tracking link in another window.

## Known limits of this build

- Cash only in Cliente (cards need the Conekta.js form; not wired).
- No chat between client and driver.
- Routes are straight-line distance + 25% when the public routing service is not reachable.
- Drive's driver location comes from the device GPS: on a laptop, use the browser's location override to move the unit.
- Weekly payouts, push notifications, invoicing, viewer portals and the Central control panel are not connected.
- Central's Agenda and Panel de Control still run on browser storage.
