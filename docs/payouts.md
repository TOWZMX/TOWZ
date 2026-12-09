# Weekly owner payouts

Built 9 Dec 2026. Backend only: Central has no screen for this yet.

## What gets paid
A card trip puts the money in TOWZ's Conekta account, so TOWZ owes the fleet owner their share
(`payout_socio_monto`, 75% of the price, with the operator's pay coming out of it). Cash trips are the
opposite: the owner holds the cash and owes TOWZ (see the running cash account).

Each week, per fleet owner, we add up the owner's card trips and net them against what they owe in cash.

A trip is included when all of these hold:
- completed, paid by card, and the payment is `capturado`;
- not yet in a payout (`payout_estatus = pendiente`, no `pago_socio`);
- finished before the end of the period (Monterrey time), so a trip missed earlier is caught up next week;
- never refunded (see "Decisions").

## Period
`ConfiguracionGlobal.payout_dia_semana` (0 = Monday, editable in admin). A run covers the full week
before the most recent payout day: run on Monday 14 Dec and it covers Mon 7 to Sun 13 Dec.

## Netting
`compensacion = min(bruto, saldo de efectivo)`; `neto = bruto - compensacion`.
- Positive neto: a `PagoSocio` in `pendiente`, to be sent by SPEI to the owner's CLABE.
- neto = 0 (the debt was bigger): the payout is created already `dispersado` with the reference
  `compensado_con_efectivo`. Nothing is transferred, and the rest of the debt stays on the account.
- The offset is recorded as a `compensacion_payout` movement (negative) in the cash account.
- If the balance falls back under the cash limit, cash is switched back on for that owner.

## Endpoints (all under /api/)
| Call | Who | What |
|---|---|---|
| `GET pagos-socios/` | admin, superusuario, consultor see all (`?organizacion=`, `?estatus=`); a fleet owner sees only their own | list; the CLABE is masked |
| `POST pagos-socios/generar/` | admin, superusuario | body `{fecha?, simular?, organizacion?}`; `simular` defaults to **true** |
| `POST pagos-socios/<id>/dispersado/` | admin, superusuario | body `{referencia}` (the SPEI tracking key); marks the trips `dispersado` |
| `POST pagos-socios/<id>/fallido/` | admin, superusuario | body `{motivo}`; the trips stay `programado`; can still be marked dispersado later |
| `POST central/cuentas-efectivo/liquidar/` | admin, superusuario | body `{organizacion, monto, nota?}`; the owner deposits cash, lowering the balance |

Errors carry a stable `codigo`, as elsewhere.

## Command (for a weekly scheduled job)
`python manage.py generar_pagos_semanales [--fecha YYYY-MM-DD] [--simular]`
Running it twice for the same period does nothing the second time. Not scheduled yet: on Railway it would be a
cron service that runs this on the payout day.

## Decisions to confirm with the manager
1. **Refunded card trips** are left out and counted as "en revisión" in the summary, for someone to look at by hand.
2. **Cancellation fees** are not paid out. **Credit trips** (government, insurers, companies) are not paid out here either.
3. **Operators with their own CLABE** (`payout_dispersion_auto`) are not handled: the whole share goes to the owner.
4. **An owner without a CLABE** is skipped while money is due, with nothing created. The summary says "sin_clabe".
5. **Sending the money is manual** for now: someone makes the SPEI transfer and enters its reference. Conekta
   can send SPEI payouts only once it enables that for the account; until then this is the safe path.
6. **Cash suspension lifts by itself** when the balance returns under the limit. That also lifts a manual
   suspension by an admin. Say so if a manual one should stay on.
7. **Payout day** is set to Monday; confirm it.
