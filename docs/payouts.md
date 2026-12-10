# Weekly owner payouts

Built 9 Dec 2026, updated the same day with the manager's answers. Central has a Pagos tab for this.

## What gets paid
A card trip puts the money in TOWZ's Conekta account, so TOWZ owes the fleet owner their share
(`payout_socio_monto`, 75% of the price, with the operator's pay coming out of it). Cash trips are the
opposite: the owner holds the cash and owes TOWZ (see the running cash account).

Each week, per fleet owner, we add up the owner's card trips and net them against what they owe in cash.

A trip is included when all of these hold:
- paid by card and the payment is `capturado`, and it is either **completed**, or **cancelled with a cancellation
  fee that was really charged** (`monto_capturado > 0`). The fee is shared like any other charge: 75% owner,
  23% TOWZ, 2% API reserve, on the amount captured (not on the price). The split is saved on the order when the
  payout is created;
- not yet in a payout (`payout_estatus = pendiente`, no `pago_socio`);
- finished before the end of the period (Monterrey time), so a trip missed earlier is caught up next week;
- never refunded, and not in dispute (`en_disputa`, see "Rules").

Credit trips (government, insurers, companies) are never part of the card payout: they are collected from the
organization. There is no "paid by the organization" marker yet, so they stay out until that exists.

## Period
`ConfiguracionGlobal.payout_dia_semana` (0 = Monday). The superuser changes it in Central's Control Panel,
Costos y condiciones, "Pago semanal a socios" (`PUT /api/central/condiciones/` with `payout_dia_semana` 0 to 6). A run covers the full week
before the most recent payout day: run on Monday 14 Dec and it covers Mon 7 to Sun 13 Dec.

## Netting
`compensacion = min(bruto, saldo de efectivo)`; `neto = bruto - compensacion`.
- Positive neto: a `PagoSocio` in `pendiente`, to be sent by SPEI to the owner's CLABE. If the owner has no
  CLABE yet, it is created `retenido` ("Retenido por falta de CLABE"): the money is not lost track of and the
  cash offset is already applied. It cannot be marked paid or failed while held. It becomes `pendiente`
  by itself the moment a CLABE is saved on the organization (a signal), or at the start of the next run.
- neto = 0 (the debt was bigger): the payout is created already `dispersado` with the reference
  `compensado_con_efectivo`. Nothing is transferred, and the rest of the debt stays on the account.
- The offset is recorded as a `compensacion_payout` movement (negative) in the cash account.
- If the balance falls back under the cash limit, cash is switched back on for that owner, **unless an admin blocked
  cash by hand** (`bloqueo_manual`): that block stays until an admin lifts it.

## Endpoints (all under /api/)
| Call | Who | What |
|---|---|---|
| `GET pagos-socios/` | admin, superusuario, consultor see all (`?organizacion=`, `?estatus=`); a fleet owner sees only their own | list; the CLABE is masked |
| `POST pagos-socios/generar/` | admin, superusuario | body `{fecha?, simular?, organizacion?}`; `simular` defaults to **true** |
| `POST pagos-socios/<id>/dispersado/` | admin, superusuario | body `{referencia}` (the SPEI tracking key); marks the trips `dispersado` |
| `POST pagos-socios/<id>/fallido/` | admin, superusuario | body `{motivo}`; the trips stay `programado`; can still be marked dispersado later |
| `POST central/cuentas-efectivo/liquidar/` | admin, superusuario | body `{organizacion, monto, nota?}`; the owner deposits cash, lowering the balance |
| `POST central/cuentas-efectivo/bloqueo/` | admin, superusuario | body `{organizacion, bloqueado, nota?}`; `true` blocks cash by hand, `false` lifts that block (cash resumes only if the balance is also under the limit) |

Errors carry a stable `codigo`, as elsewhere.

## Command (for a weekly scheduled job)
`python manage.py generar_pagos_semanales [--fecha YYYY-MM-DD] [--simular]`
Running it twice for the same period does nothing the second time, so a cron that fires twice, or a manual run after it, is harmless.

**Scheduling on Railway (needs a person in the Railway project, once):**
1. In the TOWZ project, add a new service from the same `rzc96/towz-backend` repo and name it `towz-pagos-semanales`.
2. Settings, Deploy, **Custom Start Command**: `python manage.py generar_pagos_semanales`.
3. Settings, **Cron Schedule**: `0 14 * * 1` (Mondays at 14:00 UTC, 8:00 in Monterrey).
4. Give it the same variables as the backend (use Railway variable references to the backend service, or copy `DATABASE_URL`, `SECRET_KEY` and the rest).
5. The service starts, runs the command and stops. Each run shows in its Deployments logs. In Central, **Pagos** then lists the new payouts as "Por enviar", ready for the SPEI transfer and its tracking key.

A Monday run creates the payouts but moves no money: someone still sends the transfer and records the key. Held payouts (no CLABE) and refunded or disputed trips are listed in the run's log and in the Pagos tab.

## Rules (9 Dec 2026 answers)
- **Refunded or disputed trips** (`monto_reembolsado > 0` or `en_disputa`) stay out and count as "en revisión" until Central reviews them. Clearing `en_disputa` lets the next run pick the trip up. Nothing sets `en_disputa` yet: the Conekta webhook only writes a `contracargo` audit entry. Setting the flag there is the one line left, in `apps/payments/service.py`.
- **Cancellation fees that were collected** are paid out, with the 75/23/2 split.
- **Credit trips** are excluded.
- **No CLABE**: held, released automatically (see Netting).
- **The whole owner share** goes to the owner. `Organizacion.payout_dispersion_auto` is the switch for paying the operators' part directly. That is **not built**: `payouts.dispersar_automatico` is a stub that records `dispersion_automatica_no_disponible` in the audit log and leaves the payout `pendiente` for the manual transfer. When Conekta's third-party payouts are enabled, that function is the one place to call the API.
- **A manual cash block stays on.** An admin blocks with `POST central/cuentas-efectivo/bloqueo/` (or by ticking "efectivo suspendido" in Django admin, which sets `bloqueo_manual` too). Paying the balance or a payout offset never lifts it. Lifting it is also an admin action. Both are audited (`efectivo_bloqueado_manual`, `efectivo_desbloqueado_manual`).
- **Payout day** is a Panel setting, default Monday.
- **Manual SPEI with a tracking key** stays as it is.

## Still open
1. **Credit trips** need a "paid by the organization" marker before they can be paid out.
2. **Operators with their own CLABE**: needs their CLABEs stored and Conekta's third-party payouts.
3. **Sending the money is manual** until Conekta enables SPEI payouts for the account.
4. **`en_disputa`** is never set by the webhook yet (see Rules).

## Credit orders (built 9 Dec 2026)

Government, insurer and company orders (`credito_ppd`) are collected from the organization by transfer, so the owner's share
enters a weekly payout only after TOWZ has the money.

- Central records each transfer with `POST /api/ordenes/<id>/pagos-credito/` (`monto`, `fecha_pago`, `referencia`). Admins only.
  `GET` on the same address lists the payments and the balance. Partial payments add up.
- When the payments reach the order's total, the order gets `credito_pagado_en`. From then on the weekly run includes it, in the
  period of the transfer date entered for the last payment (not the day of the trip). A payment entered late is caught by the next run.
- Rules: only a completed credit order, no future date, no amount above the balance, nothing after it is paid. Each payment is
  written to the audit log.
- This does **not** stamp the SAT payment complement. That is `POST /api/facturas/<id>/pagos/`, a separate step, so the accountant
  can reconcile the transfer first. Central has no screen for either yet.

## Automatic SPEI (built 10 Dec 2026, NOT tested against Conekta)

Off by default. It sends a payout only when **both** `PAYOUT_SPEI_AUTO=true` is set on the backend **and** the owner's organization
has `payout_dispersion_auto`. Conekta must also have enabled payouts ("Dispersiones a Terceros") on the account.

- `ConektaGateway.dispersar` posts to `/payout_orders` with the top-level fields Conekta documents (amount in cents,
  `allowed_payout_methods`, `currency`, `customer_info`, `expires_at`, `payout`, `reason`). The nested `payout` and
  `customer_info` fields are **not documented publicly**, so that part is a guess. Run it once with a test key and adjust
  `_dispersion_cuerpo` in `apps/payments/conekta.py` to what Conekta accepts.
- Success keeps the payout `pendiente` with Conekta's order id as the reference. Someone still confirms the money arrived
  with **Marcar como pagado** (a payout webhook is not handled). A failure leaves it `pendiente` for the manual transfer and
  is audited (`dispersion_automatica_fallo`). It never sends twice: a payout with a reference is skipped.
- Paying the operators directly (`payout_dispersion_auto` per operator) is still not built.
